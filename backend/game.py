"""Single authoritative simulator. Admissions come from the API via shared SQL storage."""

import asyncio
import logging
import json
import os
import socket as netsocket
import time
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from .common import (
    application,
    allowed,
    catalog,
    Presence,
    database,
    driver_counts,
    room_capacity,
    room_list,
    room_path,
    VERSION,
)
from .models import (
    Input,
    Join,
    Admission,
    Command,
    SocialCommand,
    EconomyCommand,
    HomeCommand,
)
from .store import ProfileStore
from .world import World, TownFull
from .brain import key_state
from .director import Director
from .recovery import Recovery

router = APIRouter()


class WrongRoom(Exception):
    """入场凭证属于另一条线路（不消费凭证，返回给客户端重连）。"""

    def __init__(self, room):
        super().__init__(room)
        self.room = room


class SpectateDenied(Exception):
    """观战凭证无效或未标记 spectate。"""


async def heartbeat(state):
    while True:
        try:
            summary = state.world.summary()
            await asyncio.to_thread(state.presence.publish, summary)
            online = len(state.world.residents)
            capacity = state.world.capacity
            await asyncio.to_thread(
                state.presence.publish_room,
                dict(
                    room=state.world.spectator_room,
                    online=online,
                    capacity=capacity,
                    status="open" if online < capacity else "full",
                    wsPath=room_path(state.world.spectator_room),
                    updated=summary.get("at"),
                    deepseek=bool(summary.get("deepseek")),
                    driver=driver_counts(summary.get("agents", [])),
                ),
            )
        except RedisError:
            logging.exception("Unable to publish town")
        await asyncio.sleep(1)


@asynccontextmanager
async def run_world(state):
    room = os.getenv("BAY_ROOM", "breeze")
    if len(room_list()) > 1 and not os.getenv("REDIS_URL"):
        logging.getLogger("bay.ai").warning("多线模式需要 Redis 名册")
    state.instance = f"{netsocket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
    state.world = World(state.data, capacity=room_capacity(room))
    state.world.spectator_room = room
    state.world.housing.prepare_lanes()
    state.world.brain.apply(key_state())
    logging.getLogger("bay.ai").info(
        "model.key source=%s configured=%s reason=%s",
        state.world.brain.key_state.source,
        bool(state.world.brain.key),
        state.world.brain.key_state.reason or "-",
    )
    state.world.recovery = Recovery(state.world, state.store)
    state.world.director = Director(state.world, state.instance)
    state.world.director.allow_models = not hasattr(state, "guests")
    await state.world.director.start()
    tasks = [
        asyncio.create_task(state.world.director.run()),
        asyncio.create_task(state.world.simulate()),
        asyncio.create_task(heartbeat(state)),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await state.world.director.close()


@asynccontextmanager
async def lifespan(app):
    app.state.data = catalog()
    app.state.store = ProfileStore(database(), initialize=False)
    app.state.presence = Presence()
    try:
        async with run_world(app.state):
            yield
    finally:
        app.state.presence.close()
        app.state.store.engine.dispose()


async def send_updates(socket, resident, queue, session):
    sent_view = None
    sent_wallet = None
    sent_home = None
    deadline = time.monotonic() + 2
    while True:
        packet = await queue.get()
        if packet is None:
            await socket.close(code=4002)
            return
        if session and time.monotonic() >= deadline:
            if not await asyncio.to_thread(
                socket.app.state.store.active_sessions, [session]
            ):
                await socket.close(code=4001)
                return
            deadline = time.monotonic() + 2
        # Add private deltas after coalescing snapshots. The remote control
        # socket receives only the original gameplay frame.
        if isinstance(packet, tuple):
            packet, view, wallet, home = packet
            if view is not sent_view or wallet is not sent_wallet or home != sent_home:
                frame = json.loads(packet)
                if home != sent_home:
                    frame["self"]["home"] = home
                    sent_home = home
                if view is not sent_view:
                    frame["self"]["social"] = view
                if wallet is not sent_wallet:
                    frame["self"]["economy"] = wallet
                packet = json.dumps(frame, ensure_ascii=False, separators=(",", ":"))
                sent_view = view
                sent_wallet = wallet
        await asyncio.wait_for(socket.send_text(packet), 5)


async def receive_inputs(socket, resident, queue):
    remote = queue is not resident.outbox
    while True:
        msg = await socket.receive_text()
        payload = json.loads(msg)
        if not remote and payload == {"type": "depart"}:
            return "leave"
        model = (
            {
                "input": Input,
                "social": SocialCommand,
                "economy": EconomyCommand,
                "home": HomeCommand,
            }.get(payload.get("type"), Command)
            if isinstance(payload, dict) and isinstance(payload.get("type"), str)
            else Command
        )
        command = model.model_validate(payload)
        world = socket.app.state.world
        async with world.lock:
            if remote and resident.activity.remote is not queue:
                return
            if world.recovery.retry:
                await socket.close(code=1013)
                return
            if world.director and not world.director.drive(resident, command, remote):
                continue
            if isinstance(command, (SocialCommand, EconomyCommand, HomeCommand)):
                service = {
                    "economy": world.economy,
                    "social": world.social,
                    "home": world.housing,
                }[command.type]
                change = asyncio.create_task(
                    service.act(resident, command, time.monotonic(), remote)
                )
                try:
                    await asyncio.shield(change)
                except asyncio.CancelledError:
                    # Keep the world lock until an in-flight SQL commit and its cache update agree.
                    await change
                    raise
            else:
                world.actions.act(resident, command, time.monotonic(), remote)
            if world.director:
                world.director.observe(resident, command)


async def admit(state, msg):
    world = state.world
    own_room = world.spectator_room
    payload = json.loads(msg)
    if not isinstance(payload, dict):
        raise ValueError("Expected join message")
    if getattr(state, "guests", False) and "ticket" not in payload:
        actor = world.join(Join.model_validate_json(msg))
        return actor, actor.outbox, None, False
    admission = Admission.model_validate_json(msg)
    grant = await asyncio.to_thread(state.store.consume, admission.ticket, own_room)
    if not grant:
        if admission.spectate:
            raise SpectateDenied()
        raise ValueError("Invalid admission")
    if "wrong_room" in grant:
        raise WrongRoom(grant["wrong_room"])
    if admission.spectate and not grant.get("spectate"):
        raise SpectateDenied()
    if grant.get("spectate"):
        queue = asyncio.Queue(maxsize=1)
        world.spectator_queues[id(queue)] = queue
        return None, queue, None, True
    if admission.attach:
        actor = next(
            (p for p in world.residents.values() if p.character == grant["id"]), None
        )
        if grant["kind"] != "agent" or not actor or actor.activity.control != "waiting":
            raise ValueError("No active delegation")
        a = actor.activity
        a.remote = asyncio.Queue(maxsize=1)
        a.control = "remote"
        a.intent = "等待 Agent 指令"
        a.note("Python Agent 已接管", True)
        return actor, a.remote, grant["session"], False
    if world.director:
        existing = await world.director.reconnect(grant)
        if existing:
            return existing, existing.outbox, existing.session, False
    data = await asyncio.to_thread(state.store.load_progress, grant["id"])
    if any(p.character == grant["id"] for p in world.residents.values()):
        raise ValueError("Invalid admission or already online")
    from .models import Profile

    row = Profile.model_validate_json(grant["payload"])
    actor = world.join(
        Join(type="join", kind=grant["kind"], name=row.name, id=row.id, style=row.style)
    )
    actor.session = grant["session"]
    actor.character = grant["id"]
    try:
        await world.social.connect(actor)
        await world.economy.connect(actor)
        world.recovery.restore(actor, data)
        if world.director:
            await world.director.bind(actor, force=grant["kind"] == "player")
    except Exception:
        world.economy.disconnect(actor)
        world.social.disconnect(actor)
        world.recovery.remove(actor)
        raise
    return actor, actor.outbox, actor.session, False


async def send_spectator(socket, queue):
    while True:
        packet = await queue.get()
        if packet is None:
            return
        await asyncio.wait_for(socket.send_text(packet), 5)


async def receive_spectator(socket, queue):
    prompted = False
    while True:
        msg = await socket.receive_text()
        try:
            payload = json.loads(msg)
        except ValueError:
            payload = None
        if isinstance(payload, dict) and payload.get("type") == "depart":
            return "leave"
        if not prompted:
            prompted = True
            await socket.send_json({"type": "spectate", "readonly": True})


@router.websocket("/ws/town")
@router.websocket("/ws/town/{room}")
async def live(socket: WebSocket, room: str | None = None):
    if not allowed(socket):
        await socket.close(code=1008)
        return
    await socket.accept()
    state = socket.app.state
    own_room = state.world.spectator_room
    if room is not None and room != own_room:
        with suppress(WebSocketDisconnect, RuntimeError):
            await socket.send_json(
                {"type": "rejected", "reason": "wrong_room", "room": own_room}
            )
            await socket.close(code=4010, reason="wrong_room")
        return
    resident = None
    queue = None
    session = None
    spectate = False
    explicit = False
    tasks = set()
    try:
        msg = await asyncio.wait_for(socket.receive_text(), 10)
        async with state.world.lock:
            if state.world.recovery.retry and not await state.world.recovery.flush():
                raise OverflowError("Storage temporarily unavailable")
            resident, queue, session, spectate = await admit(state, msg)
        if spectate:
            await socket.send_json(
                {
                    "type": "welcome",
                    "v": 2,
                    "spectator": True,
                    "places": list(state.world.actions.nav.places.values()),
                }
            )
            tasks = {
                asyncio.create_task(send_spectator(socket, queue)),
                asyncio.create_task(receive_spectator(socket, queue)),
            }
            finished, _ = await asyncio.wait(
                tasks, return_when=asyncio.FIRST_COMPLETED
            )
            for task in finished:
                if task.result() == "leave":
                    explicit = True
                    await socket.close(code=1000, reason="leave")
            return
        await socket.send_json(
            {
                "type": "welcome",
                "v": 2,
                "uid": resident.uid,
                "places": list(state.world.actions.nav.places.values()),
                "room": own_room,
                "capacity": state.world.capacity,
                "online": len(state.world.residents),
                "spectate": False,
            }
        )
        tasks = {
            asyncio.create_task(send_updates(socket, resident, queue, session)),
            asyncio.create_task(receive_inputs(socket, resident, queue)),
        }
        finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in finished:
            if task.result() == "leave":
                explicit = True
                await socket.close(code=1000, reason="leave")
    except WebSocketDisconnect as err:
        explicit = explicit or err.reason == "leave"
    except WrongRoom as err:
        with suppress(WebSocketDisconnect, RuntimeError):
            await socket.send_json(
                {"type": "rejected", "reason": "wrong_room", "room": err.room}
            )
            await socket.close(code=4010, reason="wrong_room")
    except SpectateDenied:
        with suppress(WebSocketDisconnect, RuntimeError):
            await socket.send_json({"type": "rejected", "reason": "spectate_denied"})
            await socket.close(code=4011, reason="spectate_denied")
    except TownFull:
        with suppress(WebSocketDisconnect, RuntimeError):
            await socket.send_json(
                {
                    "type": "rejected",
                    "reason": "room_full",
                    "room": own_room,
                    "rooms": state.presence.rooms(),
                }
            )
            await socket.close(code=1013, reason="room_full")
    except SQLAlchemyError:
        logging.exception("Game storage unavailable")
        with suppress(WebSocketDisconnect, RuntimeError):
            await socket.close(code=1013)
    except (
        ValidationError,
        ValueError,
        KeyError,
        TimeoutError,
        OverflowError,
    ) as error:
        with suppress(WebSocketDisconnect, RuntimeError):
            await socket.close(code=1013 if isinstance(error, OverflowError) else 1008)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if spectate and queue is not None:
            state.world.spectator_queues.pop(id(queue), None)
        if resident:
            world = state.world
            async with world.lock:
                if queue is not resident.outbox:
                    if resident.activity.remote is queue:
                        a = resident.activity
                        if a.intent or a.meeting or a.route:
                            world.actions.finish(resident, "Agent 已离线，已交还控制权")
                        else:
                            a.control = "manual"
                            a.remote = None
                elif not (
                    world.director
                    and resident.character
                    and await world.director.detach(resident, explicit)
                ):
                    world.housing.disconnect(resident)
                    world.economy.disconnect(resident)
                    world.social.disconnect(resident)
                    if resident.activity.mission:
                        world.actions.finish(resident, "已离线，DeepSeek 托管结束")
                    if explicit or not resident.character:
                        world.actions.disconnect(resident)
                    else:
                        world.recovery.pause(resident)
                    try:
                        await world.recovery.flush(force=True)
                    finally:
                        world.recovery.remove(resident)
                        if world.director:
                            await world.director.unbind(resident)


app = application("Breeze Bay World", lifespan)
app.include_router(router)


@app.get("/health")
async def health():
    world = app.state.world
    direct = getattr(world, "director", None)
    return {
        "status": "ok",
        "online": len(world.residents),
        "room": world.spectator_room,
        "capacity": world.capacity,
        "shards": len(room_list()),
        "deepseek": bool(world.brain.key),
        "deepseekSource": world.brain.key_state.source,
        "deepseekReason": world.brain.key_state.reason,
        "agentModels": bool(direct.config["models"]) if direct else False,
        "version": VERSION,
    }
