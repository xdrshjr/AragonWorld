"""Private apartments share one street entrance. Only layouts survive logout."""

import asyncio
import math

from .activities import pos, stop
from .navigation import Navigation
from .models import Command

DOOR = (-19.5, -5.25)
# X/Z footprint in metres. Rotation is a quarter turn around the up axis.
SIZES = {
    "sofa": (2.6, 1.2),
    "bed": (1.9, 2.5),
    "table": (1.7, 1),
    "shelf": (1.8, 0.7),
    "lamp": (0.8, 0.8),
    "plant": (1.1, 1.1),
    "desk": (1.9, 1),
    "pouf": (1.1, 1.1),
}
DEFAULT = {
    "sofa": [-1, -2.5, 0],
    "bed": [3.5, -2, 0],
    "table": [-1, -0.5, 0],
    "shelf": [-4, -2.5, 1],
    "lamp": [1, -2.5, 0],
    "plant": [-3.5, 2, 0],
    "desk": [3.5, 1.5, 0],
    "pouf": [1, 0.5, 0],
}
EMPTY = {"map": {"instances": []}}


def box(name, placement):
    x, z, turn = placement
    w, d = SIZES[name]
    if turn % 2:
        w, d = d, w
    return x, z, w / 2, d / 2


def overlaps(a, b, gap=0):
    return abs(a[0] - b[0]) < a[2] + b[2] + gap and abs(a[1] - b[1]) < a[3] + b[3] + gap


class Surface:
    def free(self, x, z):
        return (
            abs(x) < self.width
            and abs(z) < self.depth
            and all(abs(x - a) >= w or abs(z - b) >= d for a, b, w, d in self.obstacles)
        )


class BoardLanes(Surface):
    width, depth = 29.37, 24.37

    def __init__(self, world):
        self.obstacles = [(x, z, w + 0.34, d + 0.34) for x, z, w, d in world.obstacles]
        self.elevation = world.elevation


class Apartment(Surface):
    width, depth = 4.65, 3.65

    def __init__(self, revision, layout):
        self.revision = revision
        self.layout = DEFAULT if layout is None else layout
        self.obstacles = []
        for key, placement in self.layout.items():
            x, z, w, d = box(key, placement)
            self.obstacles.append((x, z, w + 0.26, d + 0.26))
        self.nav = Navigation(self, EMPTY, (9, 7))

    def elevation(self, x, z):
        return 0.055


class Housing:
    def __init__(self, world):
        self.world = world
        self.lanes = BoardLanes(world)
        self.board_nav = None
        self.rooms = {}
        self.invites = {}
        self.cooldown = {}
        self.edits = {}

    @property
    def online(self):
        return self.world.social.online

    def space(self, p):
        if p.room:
            return self.rooms[p.room]
        return self.lanes if p.riding else self.world

    def prepare_lanes(self):
        if self.board_nav is None:
            self.board_nav = Navigation(self.lanes, EMPTY)
        return self.board_nav

    def navigation(self, p):
        if p.room:
            return self.rooms[p.room].nav
        if p.riding:
            return self.prepare_lanes()
        return self.world.actions.nav

    def occupants(self, key):
        return [p for p in self.online.values() if p.room == key]

    def view(self, p):
        key = p.character
        room = self.rooms.get(p.room)
        return dict(
            door=DOOR,
            owner=p.room,
            invited=self.invites.get(key, (None,))[0],
            sent=[k for k, (owner, _) in self.invites.items() if owner == key],
            visitors=[
                v.character for v in self.occupants(p.room) if v.character != p.room
            ]
            if room
            else [],
            revision=room.revision if room else 0,
            layout=room.layout if room else None,
            sizes=SIZES if room else None,
        )

    def transfer(self, p, key, point):
        stop(p)
        p.riding = False
        p.room = key
        p.x, p.z = point
        p.y = self.space(p).elevation(*point)
        p.motion = "Idle"
        p.facing = 0 if not key else math.pi
        a = p.activity
        a.place = None
        a.messages = []
        a.intent = ""
        a.dirty = True
        self.world.economy.clear(p.character)

    def exit(self, p, reason="已回到街区"):
        key = p.room
        if key and key == p.character:
            for member in self.occupants(key):
                if member is not p:
                    self.exit(member, "屋主已离开，你已返回街区")
            self.rooms.pop(key, None)
            for guest, (owner, _) in list(self.invites.items()):
                if owner == key:
                    self.invites.pop(guest)
                    self.online[guest].activity.note("屋主已离开，邀请已结束")
        self.transfer(p, None, DOOR)
        p.activity.note(reason)

    def disconnect(self, p):
        if p.room:
            self.exit(p)
        if p.riding:
            stop(p)
            p.riding = False
            p.activity.intent = ""
            p.activity.place = None
        for table in (self.invites, self.cooldown, self.edits):
            table.pop(p.character, None)

    def friend(self, owner, guest):
        return (
            owner in self.rooms and self.world.social.status(owner, guest) == "friend"
        )

    def tick(self, now):
        for guest, (owner, end) in list(self.invites.items()):
            if now >= end or not self.friend(owner, guest):
                self.invites.pop(guest)
                self.online[guest].activity.note("访客邀请已失效")
        for p in self.online.values():
            if (
                p.room
                and p.room != p.character
                and not self.friend(p.room, p.character)
            ):
                self.exit(p, "访问权限已结束")

    async def edit(self, p, cmd, now):
        key = p.character
        if not p.room or p.room != key:
            return "只有屋主可以布置家具"
        room = self.rooms[key]
        if cmd.revision != room.revision:
            return "布局已更新，请重新选择"
        if cmd.item not in SIZES or now < self.edits.get(key, 0):
            return "请选择家具或稍后再试"
        self.edits[key] = now + 0.18
        layout = dict(room.layout)
        layout.pop(cmd.item, None)
        if cmd.action == "move":
            if cmd.x is None or cmd.z is None:
                return "请选择位置"
            placement = [cmd.x, cmd.z, cmd.turn]
            rect = box(cmd.item, placement)
            x, z, w, d = rect
            if (
                abs(x) + w > 4.9
                or abs(z) + d > 3.85
                or overlaps(rect, (0, 3.35, 1.6, 0.85))
            ):
                return "请避开墙壁和门口地垫"
            if any(overlaps(rect, box(k, v), 0.03) for k, v in layout.items()):
                return "这里已有家具"
            if any(overlaps(rect, (*pos(v), 0.29, 0.29)) for v in self.occupants(key)):
                return "这里有人，请换个位置"
            layout[cmd.item] = placement
        if layout == room.layout:
            return "布局未变化"
        nxt = Apartment(room.revision + 1, layout)
        for v in self.occupants(key):
            if nxt.nav.path(pos(v), (0, 3)) is None:
                return "请为每位居民留出通往门口的路"
        saved = await asyncio.to_thread(
            self.world.recovery.store.save_home, key, room.revision, layout
        )
        if not saved:
            return "保存冲突，请重新进屋"
        self.rooms[key] = nxt
        for v in self.occupants(key):
            if v.activity.route:
                stop(v)
                v.activity.intent = ""
                v.activity.note("布局变化，请重新选择落脚点")
        return "家具已收纳" if cmd.action == "stow" else "布置已保存"

    async def perform(self, p, cmd, now):
        a, key, op = p.activity, p.character, cmd.action
        if not key or a.control != "manual":
            return "请先登录并接管角色"
        self.tick(now)
        if op == "exit" and p.room:
            self.exit(p)
            return "已回到街区"
        if op == "park" and p.riding:
            stop(p)
            a.intent = ""
            a.place = None
            p.riding = False
            return "已收起悬浮板"
        if a.meeting or a.pending:
            return "请先结束约见"
        if op in ("move", "stow"):
            return await self.edit(p, cmd, now)
        if op == "dismiss":
            target = cmd.target
            if self.invites.get(key, (None,))[0] == target and target:
                self.invites.pop(key)
                self.online[target].activity.note("对方婉拒了邀请")
                return "已婉拒邀请"
            if target and self.invites.get(target, (None,))[0] == key:
                self.invites.pop(target)
                self.online[target].activity.note("屋主撤回了邀请")
                return "已撤回邀请"
            guest = self.online.get(target)
            if guest and guest is not p and guest.room == key:
                self.exit(guest, "屋主结束了此次访问")
                return "已送客"
            return "邀请已结束"
        if op == "invite":
            guest = self.online.get(cmd.target)
            if (
                not guest
                or not self.friend(key, cmd.target)
                or guest.room
                or guest.activity.control != "manual"
            ):
                return "请邀请街区中空闲的在线好友"
            if cmd.target in self.invites or now < self.cooldown.get(key, 0):
                return "已有邀请或操作太快"
            if (
                len(self.occupants(key))
                + sum(owner == key for owner, _ in self.invites.values())
                >= 4
            ):
                return "住宅最多容纳四位居民"
            self.invites[cmd.target] = (key, now + 90)
            self.cooldown[key] = now + 2
            guest.activity.note("收到做客邀请，打开「住宅」查看")
            return "已邀请好友，90 秒内有效"
        if p.room:
            return "请先回到街区"
        if op == "go":
            return self.world.actions.command(
                p, Command(type="navigate", x=DOOR[0], z=DOOR[1]), now, False
            )
        if a.route or p.dx or p.dz:
            return "请先停下"
        if op == "ride":
            if not self.lanes.free(*pos(p)):
                return "这里太窄，请走到空旷处"
            p.riding = True
            return "已踏上悬浮板，可移动或点选导航"
        if op != "enter":
            return "当前无法操作"
        if math.dist(pos(p), DOOR) > 1.35:
            return "请先到达住宅入口"
        owner = cmd.target or key
        if owner != key:
            if (
                not self.friend(owner, key)
                or self.invites.get(key, (None,))[0] != owner
            ):
                return "需要屋主的有效邀请"
            if len(self.occupants(owner)) >= 4:
                return "住宅已满"
        else:
            rev, layout = await asyncio.to_thread(
                self.world.recovery.store.load_home, key
            )
            self.rooms[key] = Apartment(rev, layout)
        self.invites.pop(key, None)
        occupants = self.occupants(owner)
        spot = next(
            (
                (x, z)
                for z in (3.15, 3.55, 2.9)
                for x in (0, -0.91, 0.91, -1.3, 1.3)
                if all(math.dist((x, z), pos(q)) > 0.67 for q in occupants)
            ),
            (0, 3),
        )
        self.transfer(p, owner, spot)
        if owner != key:
            self.online[owner].activity.note("好友已到访")
        return "欢迎回家" if owner == key else "已进入好友的家"

    async def act(self, p, cmd, now, remote=False):
        a = p.activity
        if cmd.request and cmd.request in a.receipts:
            return
        result = (
            "临时接管不能操作住宅和交通" if remote else await self.perform(p, cmd, now)
        )
        a.note(result)
        a.receipt(cmd.request, result)
