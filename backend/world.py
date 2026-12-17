"""One authoritative town per process. Slow sockets only retain the newest snapshot."""

import asyncio
import json
import math
import os
import time
from dataclasses import dataclass, field
from uuid import uuid4

from .models import Input, Join, Profile
from .activities import Activity, Activities
from .life import TownLife
from .brain import Brain, MODEL, public_reason
from .social import Social
from .economy import Economy
from .housing import Housing, DOOR


class TownFull(Exception):
    """The current room has reached its configured capacity."""


def spawn_points(capacity):
    """按容量生成出生点：优先顺序与原固定列表一致，容量增长时向两侧扩展。"""
    span = min(8, max(6, math.ceil(capacity / 6)))
    order = [0]
    for i in range(1, span + 1):
        order += [i, -i]
    return [(i * 2.25, z) for z in (-3.74, -1.5, 0.75, 3.5, 5) for i in order]


@dataclass
class Resident:
    profile: Profile
    kind: str
    x: float
    z: float
    y: float = 0.112
    uid: str = field(default_factory=lambda: uuid4().hex)
    outbox: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=1))
    facing: float = 0
    motion: str = "Idle"
    dx: float = 0
    dz: float = 0
    wave_until: float = 0
    move_until: float = 0
    character: str | None = None
    room: str | None = None
    riding: bool = False
    session: str | None = None
    autonomous: bool = False
    grace: float = 0
    epoch: int = 0
    activity: Activity = field(default_factory=Activity)

    def accept(self, command: Input, now: float):
        length = max(1, math.hypot(command.x, command.z))
        speed = (6.3 if self.riding else 4.2 if command.run else 2.1) / length
        self.dx, self.dz = command.x * speed, command.z * speed
        self.move_until = now + 0.45
        if command.wave and self.wave_until <= now:
            self.wave_until = now + 2
        if self.dx or self.dz:
            self.wave_until = 0

    def advance(self, now, dt, world):
        if now >= self.move_until:
            self.dx = self.dz = 0
        old = self.x, self.z
        if self.dx or self.dz:
            self.facing = math.atan2(self.dx, self.dz)
            x, z = self.x + dt * self.dx, self.z + dt * self.dz
            if world.free(x, self.z):
                self.x = x
            if world.free(self.x, z):
                self.z = z
        self.motion = "Wave" if now < self.wave_until else "Idle"
        if old != (self.x, self.z):
            self.motion = "Run" if math.hypot(self.dx, self.dz) > 2.2 else "Walk"
        self.y = world.elevation(self.x, self.z)

    def snapshot(self, masked=False):
        return dict(
            uid=self.uid,
            character_id=self.character,
            indoor=bool(self.room),
            riding=self.riding,
            hidden=masked,
            kind=self.kind,
            **self.profile.model_dump(),
            x=DOOR[0] if masked else round(self.x, 3),
            y=self.y,
            z=DOOR[1] if masked else round(self.z, 3),
            yaw=0 if masked else round(self.facing, 4),
            action="Idle" if masked else self.motion,
            control="autonomous" if self.autonomous else self.activity.control,
            intent="在室内" if masked else self.activity.intent,
        )


class World:
    def __init__(self, data, capacity: int = 32):
        self.capacity = capacity
        self.spectator_queues = {}
        self.spectator_room = os.getenv("BAY_ROOM", "breeze")
        self.presets = data["styles"]["presets"]
        self.residents: dict[str, Resident] = {}
        self.obstacles = []
        self.roads = []
        for obj in data["map"]["instances"]:
            asset = data["manifest"]["assets"][obj["id"]]
            x, _, z = obj["position"]
            collider = asset["collider"]
            if asset.get("surface") == "road":
                self.roads.append((x, z, obj["yaw"], asset["links"]))
            if not collider or asset["type"] == "characters":
                continue
            if "box" in collider:
                w, _, d = collider["box"]
                w, d = w / 2, d / 2
            else:
                w = d = collider["radius"]
            if obj["yaw"] % 180:
                w, d = d, w
            self.obstacles.append(
                (x, z, w * obj["scale"] + 0.24, d * obj["scale"] + 0.24)
            )

        self.actions = Activities(self, data)
        self.life = TownLife(self.actions.nav, data)
        self.brain = Brain(self, "")
        self.social = Social(self)
        self.economy = Economy(self)
        self.housing = Housing(self)
        self.lock = asyncio.Lock()
        self.recovery = None
        self.director = None

    def free(self, x, z):
        return (
            abs(x) < 29.7
            and abs(z) < 24.7
            and not any(
                abs(x - a) < w and abs(z - b) < d for a, b, w, d in self.obstacles
            )
        )

    def elevation(self, x, z):
        for a, b, yaw, links in self.roads:
            u, v = x - a, z - b
            if max(abs(u), abs(v)) > 5:
                continue
            for _ in range((yaw // 90) % 4):
                u, v = -v, u
            if len(links) == 2 and set(links) == {"N", "E"}:
                return (
                    0.016
                    if math.hypot(max(0, 3 - u), max(0, 3 + v)) < 6
                    and (u < 3 or v > -3)
                    else 0.112
                )
            if abs(v) < 3:
                return 0.016
        return 0.112

    def join(self, request: Join):
        profile = Profile(
            name=request.name,
            id=request.id,
            style=request.style or self.presets[request.id],
        )
        if len(self.residents) >= self.capacity:
            raise TownFull(f"Room full: {len(self.residents)}/{self.capacity}")
        for x, z in spawn_points(self.capacity):
            if self.free(x, z) and all(
                p.room or math.hypot(p.x - x, p.z - z) > 1.6
                for p in self.residents.values()
            ):
                break
        else:
            raise OverflowError("No open spawn point")
        player = Resident(profile, request.kind, x, z)
        self.residents[player.uid] = player
        return player

    def ai_state(self):
        d = self.director
        cfg = d.config if d else {}
        return dict(
            model=MODEL,
            configured=bool(self.brain.key),
            auto=bool(cfg.get("models")) if d else False,
            hourly=int(cfg.get("hourly", 0)) if d else 0,
            blocked=d.global_block() if d else None,
        )

    def summary(self):
        return dict(
            room=self.spectator_room,
            capacity=self.capacity,
            agents=self.director.overview() if self.director else [],
            life=self.life.snapshot(),
            deepseek=bool(self.brain.key),
            deepseekReason=public_reason(self.brain.key_state.reason),
            ai=self.ai_state(),
            at=time.time(),
            residents=[
                {k: v for k, v in r.snapshot(bool(r.room)).items() if k != "style"}
                for r in self.residents.values()
            ],
        )

    async def simulate(self):
        last = time.monotonic()
        while True:
            await asyncio.sleep(1 / 15)
            now = time.monotonic()
            dt, last = min(now - last, 0.1), now
            if (
                not self.director
                and not self.residents
                and not (self.recovery and self.recovery.retry)
            ):
                self.life.update()
                continue
            async with self.lock:
                if self.recovery and self.recovery.retry:
                    if now < self.recovery.next_save:
                        continue
                    if not await self.recovery.flush():
                        continue
                self.tick(now, dt)
                if not self.recovery or await self.recovery.flush():
                    self.publish(now)

    def tick(self, now, dt):
        self.social.expire(now)
        self.housing.tick(now)
        self.economy.tick()
        self.life.update()
        if self.director:
            self.director.locals_tick(now, dt)
        for resident in list(self.residents.values()):
            self.brain.update(resident, now)
            if not self.actions.walk(resident, now, dt):
                resident.advance(now, dt, self.housing.space(resident))
        self.actions.update(now)

    def publish(self, now):
        groups = {}
        for client in self.residents.values():
            if self.director and client.character and not client.session:
                continue
            a = client.activity
            if a.meeting and a.meeting.guide and client.uid == a.meeting.guest:
                continue
            if client.room not in groups:
                groups[client.room] = [
                    r.snapshot(r.room != client.room)
                    if r.room
                    else {**r.snapshot(), "hidden": bool(client.room)}
                    for r in self.actions.people.values()
                    if r.uid not in self.actions.citizens
                    or (client.room and r.room == client.room)
                ]
            payload = json.dumps(
                dict(
                    v=2,
                    type="state",
                    residents=groups[client.room],
                    self={
                        **a.private(now, client.uid),
                        **(
                            self.director.private(client)
                            if self.director and client.character
                            else {}
                        ),
                    },
                    life=self.life.snapshot(),
                    deepseek=bool(self.brain.key),
                    deepseekReason=public_reason(self.brain.key_state.reason),
                    ai=self.ai_state(),
                ),
                separators=(",", ":"),
                ensure_ascii=False,
            )
            for queue in (client.outbox, a.remote):
                if queue is None:
                    continue
                if queue.full():
                    queue.get_nowait()
                if queue is client.outbox and client.character:
                    # Keep the matching private views even when a slow socket
                    # skips frames or a transfer happens during session checks.
                    queue.put_nowait(
                        (
                            payload,
                            self.social.views.get(client.character),
                            self.economy.views.get(client.character),
                            self.housing.view(client),
                        )
                    )
                elif queue is a.remote:
                    reduced = json.loads(payload)
                    for field in ("agency", "memory", "history"):
                        reduced["self"].pop(field, None)
                    queue.put_nowait(
                        json.dumps(reduced, ensure_ascii=False, separators=(",", ":"))
                    )
                else:
                    queue.put_nowait(payload)
        if self.spectator_queues:
            roster = groups.get(None)
            readonly = json.dumps(
                dict(
                    v=2,
                    type="state",
                    residents=roster
                    if roster is not None
                    else [r.snapshot() for r in self.residents.values()],
                    self={"control": "manual", "intent": "观战中", "sequence": 0},
                    life=self.life.snapshot(),
                    deepseek=bool(self.brain.key),
                    deepseekReason=public_reason(self.brain.key_state.reason),
                    ai=self.ai_state(),
                    spectate=True,
                ),
                separators=(",", ":"),
                ensure_ascii=False,
            )
            for q in list(self.spectator_queues.values()):
                if q.full():
                    q.get_nowait()
                q.put_nowait(readonly)
