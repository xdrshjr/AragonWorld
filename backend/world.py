"""One authoritative town per process. Slow sockets only retain the newest snapshot."""

import asyncio
import json
import math
import time
from dataclasses import dataclass, field
from uuid import uuid4

from .models import Input, Join, Profile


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
    session: str | None = None

    def accept(self, command: Input, now: float):
        length = max(1, math.hypot(command.x, command.z))
        speed = (4.2 if command.run else 2.1) / length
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

    def snapshot(self):
        return dict(
            uid=self.uid,
            character_id=self.character,
            kind=self.kind,
            **self.profile.model_dump(),
            x=round(self.x, 3),
            y=self.y,
            z=round(self.z, 3),
            yaw=round(self.facing, 4),
            action=self.motion,
        )


class World:
    def __init__(self, data):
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
        if len(self.residents) >= 32:
            raise OverflowError("Town is full")
        locations = [
            (i * 2.25, z)
            for z in (-3.74, -1.5, 0.75, 3.5, 5)
            for i in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6)
        ]
        for x, z in locations:
            if self.free(x, z) and all(
                math.hypot(p.x - x, p.z - z) > 1.6 for p in self.residents.values()
            ):
                break
        else:
            raise OverflowError("No open spawn point")
        player = Resident(profile, request.kind, x, z)
        self.residents[player.uid] = player
        return player

    def summary(self):
        return dict(
            at=time.time(),
            residents=[
                {k: v for k, v in r.snapshot().items() if k != "style"}
                for r in self.residents.values()
            ],
        )

    async def simulate(self):
        last = time.monotonic()
        while True:
            await asyncio.sleep(1 / 15)
            now = time.monotonic()
            dt, last = min(now - last, 0.1), now
            if not self.residents:
                continue
            for resident in self.residents.values():
                resident.advance(now, dt, self)
            payload = json.dumps(
                dict(
                    v=2,
                    type="state",
                    residents=[r.snapshot() for r in self.residents.values()],
                ),
                separators=(",", ":"),
            )
            for client in self.residents.values():
                if client.outbox.full():
                    client.outbox.get_nowait()
                client.outbox.put_nowait(payload)
