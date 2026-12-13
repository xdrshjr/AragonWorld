"""Single authoritative simulator. Admissions come from the API via shared SQL storage."""

import asyncio
import logging
import json
import time
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from redis.exceptions import RedisError

from .common import application, allowed, catalog, Presence, database
from .models import Input, Join, Admission
from .store import ProfileStore
from .world import World

router = APIRouter()


async def heartbeat(state):
    while True:
        try:
            await asyncio.to_thread(state.presence.publish, state.world.summary())
        except RedisError:
            logging.exception("Unable to publish town")
        await asyncio.sleep(1)


@asynccontextmanager
async def run_world(state):
    state.world = World(state.data)
    tasks = [
        asyncio.create_task(state.world.simulate()),
        asyncio.create_task(heartbeat(state)),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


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


async def send_updates(socket, resident):
    deadline = time.monotonic() + 2
    while True:
        packet = await resident.outbox.get()
        if resident.session and time.monotonic() >= deadline:
            if not await asyncio.to_thread(
                socket.app.state.store.active_sessions, [resident.session]
            ):
                await socket.close(code=4001)
                return
            deadline = time.monotonic() + 2
        await asyncio.wait_for(socket.send_text(packet), 5)


async def receive_inputs(socket, resident):
    while True:
        msg = await socket.receive_text()
        resident.accept(Input.model_validate_json(msg), time.monotonic())


async def admit(state, msg):
    world = state.world
    payload = json.loads(msg)
    if not isinstance(payload, dict):
        raise ValueError("Expected join message")
    if getattr(state, "guests", False) and "ticket" not in payload:
        return world.join(Join.model_validate_json(msg))
    grant = await asyncio.to_thread(
        state.store.consume, Admission.model_validate_json(msg).ticket
    )
    if not grant or any(p.character == grant["id"] for p in world.residents.values()):
        raise ValueError("Invalid admission or already online")
    from .models import Profile

    row = Profile.model_validate_json(grant["payload"])
    actor = world.join(
        Join(type="join", kind=grant["kind"], name=row.name, id=row.id, style=row.style)
    )
    actor.session = grant["session"]
    actor.character = grant["id"]
    if grant["x"] is not None and world.free(grant["x"], grant["z"]):
        actor.x, actor.z = grant["x"], grant["z"]
    return actor


@router.websocket("/ws/town")
async def live(socket: WebSocket):
    if not allowed(socket):
        await socket.close(code=1008)
        return
    await socket.accept()
    state = socket.app.state
    resident = None
    tasks = set()
    try:
        msg = await asyncio.wait_for(socket.receive_text(), 10)
        resident = await admit(state, msg)
        await socket.send_json({"type": "welcome", "v": 2, "uid": resident.uid})
        tasks = {
            asyncio.create_task(send_updates(socket, resident)),
            asyncio.create_task(receive_inputs(socket, resident)),
        }
        finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in finished:
            task.result()
    except WebSocketDisconnect:
        pass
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
        if resident:
            try:
                if resident.character:
                    await asyncio.to_thread(
                        state.store.position, resident.character, resident.x, resident.z
                    )
            finally:
                state.world.residents.pop(resident.uid, None)


app = application("Breeze Bay World", lifespan)
app.include_router(router)


@app.get("/health")
async def health():
    return {"status": "ok", "online": len(app.state.world.residents)}
