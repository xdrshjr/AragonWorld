"""Half-metre navigation lattice in the same X/Z space as Blender exports."""

import math
from heapq import heappop, heappush
from functools import lru_cache

LABELS = {"cafe": "咖啡馆", "bench": "长椅", "mailbox": "信箱"}
DIRECTIONS = [(i, j) for i in (-0.5, 0, 0.5) for j in (-0.5, 0, 0.5) if i or j]


class Navigation:
    def __init__(self, world, data, bounds=(59, 49)):
        self.world = world
        self.places = {}
        crossings = []
        counts = {}
        for obj in data["map"]["instances"]:
            kind = obj["id"]
            x, _, z = obj["position"]
            if kind == "zebra":
                crossings.append((x, z, obj["yaw"] % 180))
            point = data["manifest"]["assets"][kind].get("interaction", {}).get("point")
            if not point or kind not in LABELS:
                continue
            a = math.radians(obj["yaw"])
            u, _, v = point
            x += obj["scale"] * (math.cos(a) * u + math.sin(a) * v)
            z += obj["scale"] * (math.cos(a) * v - math.sin(a) * u)
            counts[kind] = counts.get(kind, 0) + 1
            suffix = "" if kind == "cafe" else str(counts[kind])
            key = kind + suffix
            self.places[key] = dict(
                id=key,
                kind=kind,
                name=LABELS[kind] + suffix,
                x=round(x, 3),
                z=round(z, 3),
            )
        self.cost = {}
        for i in range(-bounds[0], bounds[0] + 1):
            for j in range(-bounds[1], bounds[1] + 1):
                x, z = i / 2, j / 2
                if not world.free(x, z):
                    continue
                zebra = any(
                    abs(x - a) <= (5 if rot else 1.25)
                    and abs(z - b) <= (1.25 if rot else 5)
                    for a, b, rot in crossings
                )
                self.cost[x, z] = 1 if zebra or world.elevation(x, z) > 0.1 else 2.4
        self.neighbors = lru_cache(maxsize=len(self.cost))(self._neighbors)

    def clear(self, start, end):
        """Segment vs expanded collider, including narrow diagonal corner clips."""
        x, z = start
        dx, dz = end[0] - x, end[1] - z
        for a, b, w, d in self.world.obstacles:
            if abs(x - a) > w + abs(dx) or abs(z - b) > d + abs(dz):
                continue
            lo, hi = 0, 1
            for p, step, r in ((x - a, dx, w), (z - b, dz, d)):
                if not step:
                    if abs(p) >= r:
                        break
                    continue
                t1, t2 = (-r - p) / step, (r - p) / step
                lo, hi = max(lo, min(t1, t2)), min(hi, max(t1, t2))
                if lo >= hi:
                    break
            else:
                return False
        return True

    def anchor(self, p):
        x, z = (round(v * 2) / 2 for v in p)
        candidates = [(x, z)] + [(x + i, z + j) for i, j in DIRECTIONS]
        return next(
            (
                q
                for q in sorted(candidates, key=lambda q: math.dist(p, q))
                if q in self.cost and self.clear(p, q)
            ),
            None,
        )

    def _neighbors(self, p):
        x, z = p
        edges = []
        for i, j in DIRECTIONS:
            q = (x + i, z + j)
            if (
                q not in self.cost
                or (x + i, z) not in self.cost
                or (x, z + j) not in self.cost
            ):
                continue
            if i and j and not self.clear(p, q):
                continue
            edges.append((q, math.hypot(i, j) * (self.cost[q] + self.cost[p]) / 2))
        return edges

    def path(self, start, end):
        if not self.world.free(*end):
            return None
        if start == end:
            return []
        if math.dist(start, end) < 0.75 and self.clear(start, end):
            return [end]
        first, last = self.anchor(start), self.anchor(end)
        if not first or not last:
            return None
        queue = [(math.dist(first, last), 0, first)]
        previous = {first: None}
        best = {first: 0}
        while queue:
            _, distance, p = heappop(queue)
            if distance > best[p]:
                continue
            if p == last:
                points = []
                while p is not None:
                    points.append(p)
                    p = previous[p]
                route = [start]
                for q in [*reversed(points), end]:
                    if q == route[-1]:
                        continue
                    if len(route) > 1:
                        a, b = route[-2:]
                        if (b[0] - a[0]) * (q[1] - b[1]) == (b[1] - a[1]) * (
                            q[0] - b[0]
                        ) and math.dist(a, q) >= math.dist(a, b):
                            route.pop()
                    route.append(q)
                return route[1:]
            for q, step in self.neighbors(p):
                new = distance + step
                if new < best.get(q, math.inf):
                    best[q] = new
                    previous[q] = p
                    heappush(queue, (new + math.dist(q, last), new, q))
        return None
