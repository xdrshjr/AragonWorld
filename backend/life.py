"""A shared 48-minute day and deterministic, restart-safe resident schedules."""

from functools import lru_cache
import math
import time

# label, opening hour, closing hour, counter interaction
SHOPS = {
    "cafe": ("咖啡馆", 7, 22, "领取了海盐拿铁"),
    "florist": ("花店", 8, 18, "挑选了一束雏菊"),
    "post": ("邮局", 9, 17, "盖上了海风镇邮戳"),
    "market": ("集市", 6, 21, "尝了今天的鲜果"),
}
# Display name, day job, workplace, rest stop, social stop
LOCALS = {
    "Mia": ("米娅", "冲咖啡", "cafe", "bench3", "bench4"),
    "Pip": ("小芽", "整理花束", "florist", "bench2", "bench3"),
    "Kai": ("阿凯", "分拣信件", "post", "bench4", "bench5"),
    "Coco": ("可可", "照看果摊", "market", "bench5", "bench4"),
    "Leo": ("里奥", "送信", "mailbox2", "bench1", "bench5"),
    "Mochi": ("团子", "收明信片", "mailbox1", "bench3", "bench2"),
}
CHOICES = {"coffee": "聊咖啡", "mail": "聊旅行"}


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def schedule(key, hour):
    name, job, work, rest, social = LOCALS[key]
    opening, closing = SHOPS[work][1:3] if work in SHOPS else (8, 17)
    if hour in (12, 13, 19, 20) and (
        work not in SHOPS or hour == 12 or hour >= closing
    ):
        return "和朋友见面", social
    if opening <= hour < closing:
        return job, work
    if hour in (6, 18):
        return "街区散步", social
    return "休息", rest


class TownLife:
    def __init__(self, nav, data):
        self.nav = nav
        self.counters = {"cafe": nav.places["cafe"]}
        for obj in data["map"]["instances"]:
            key = obj["id"]
            if key in SHOPS and key != "cafe":
                x, _, z = obj["position"]
                offset = (
                    data["manifest"]["assets"][key]["interaction"]["point"][2]
                    * obj["scale"]
                )
                self.counters[key] = dict(
                    id=key,
                    name=SHOPS[key][0],
                    x=x,
                    z=round(z + offset + 0.25, 3),
                    kind="shop",
                )
        self.points = {**nav.places, **self.counters}
        self.path = lru_cache(maxsize=96)(self._path)
        self.npcs = {}
        self.active = {}
        self.update()

    def _point(self, key, place):
        p = self.points[place]
        side = 1 if key in ("Mia", "Kai") else -1
        for dx, dz in ((side * 0.95, 0.45), (-side * 0.95, 0.45), (0, 0.65), (0, 0)):
            pt = p["x"] + dx, p["z"] + dz
            if self.nav.world.free(*pt):
                return pt
        raise ValueError(place)

    def approach(self, key):
        """Stop alongside a resident, including when walking to the next shift."""
        x, z = self.active.get(
            key, self._point(key, schedule(key, int(self.time[:2]))[1])
        )
        for dx, dz in ((0, 1.15), (1.15, 0), (-1.15, 0), (0, -1.15)):
            if self.nav.world.free(x + dx, z + dz) and self.nav.clear(
                (x, z), (x + dx, z + dz)
            ):
                return x + dx, z + dz
        return x, z

    def _path(self, key, origin, target):
        start = self._point(key, origin)
        end = self._point(key, target)
        return [start, *(self.nav.path(start, end) or [])]

    def update(self, stamp=None):
        seconds = (time.time() if stamp is None else stamp) % 2880
        minute = int(seconds // 2)
        hour = minute // 60
        self.time = clock(minute)
        self.shops = {
            k: dict(
                **v,
                open=SHOPS[k][1] <= hour < SHOPS[k][2],
                hours=f"{SHOPS[k][1]:02d}:00–{SHOPS[k][2]:02d}:00",
            )
            for k, v in self.counters.items()
        }
        if self.active:
            return
        for key, (name, *_) in LOCALS.items():
            status, where = schedule(key, hour)
            prev = schedule(key, (hour - 1) % 24)[1]
            path = self.path(key, prev, where)
            x, z = path[0]
            left = (seconds % 120) * 1.65
            action = "Idle"
            yaw = 0
            for u, v in path[1:]:
                length = math.hypot(u - x, v - z)
                if left < length:
                    yaw = math.atan2(u - x, v - z)
                    x += (u - x) * left / length
                    z += (v - z) * left / length
                    action = "Walk"
                    break
                left -= length
                x, z = u, v
            self.npcs[key] = dict(
                id=key,
                name=name,
                status=status,
                where=self.points[where]["name"],
                x=round(x, 3),
                z=round(z, 3),
                y=self.nav.world.elevation(x, z),
                yaw=yaw,
                action=action,
            )

    def snapshot(self):
        return dict(
            time=self.time,
            npcs=list(self.npcs.values()),
            shops=list(self.shops.values()),
        )

    def service(self, key):
        shop = self.shops[key]
        return (
            SHOPS[key][3]
            if shop["open"]
            else shop["name"] + "已打烊 · 营业 " + shop["hours"]
        )

    def talk(self, r, key, choice, now):
        a = r.activity
        npc = self.npcs.get(key)
        if not npc or npc.get("indoor") or npc.get("paused") or choice not in CHOICES:
            return a.note("请选择居民和话题")
        if math.hypot(r.x - npc["x"], r.z - npc["z"]) > 2.6:
            return a.note("请先走近" + npc["name"])
        if now < a.talk_after:
            return a.note("请稍后再聊")
        a.talk_after = now + 1
        previous = a.memory.get(key)
        old = previous["choice"] if previous else None
        count = previous["count"] + 1 if previous else 1
        lead = {
            None: "初次见面，欢迎来海风镇！",
            "coffee": "还记得你爱聊咖啡，今天也带杯拿铁吗？",
            "mail": "上次聊到旅行，你的明信片寄出去了吗？",
        }[old]
        suggestion = "cafe" if choice == "coffee" else "mailbox2"
        line = (
            lead
            + ("店里正飘着豆香。" if self.shops["cafe"]["open"] else "咖啡馆七点开门。")
            if choice == "coffee"
            else lead + "邮局东边有个信箱。"
        )
        director = getattr(self.nav.world, "director", None)
        if director:
            if key not in director.locals:
                return a.note("请到主线路找" + npc["name"])
            if not director.policies[key]["chat"] or director.w.social.blocked(
                r, director.locals[key]
            ):
                return a.note("这位居民暂时无法交谈")
            director.encounter(r, key, CHOICES[choice])
        a.memory[key] = dict(
            count=count, choice=choice, line=line, suggestion=suggestion
        )
        r.facing = math.atan2(npc["x"] - r.x, npc["z"] - r.z)
        r.wave_until = now + 2
        a.trace(
            "居民对话",
            f"{npc['name']} · 第 {count} 次 · {CHOICES.get(old, '初识')} → {CHOICES[choice]} · {line}",
        )
        return a.note(npc["name"] + "说「" + line + "」", True)
