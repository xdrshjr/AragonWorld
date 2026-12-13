"""Single-world market access. Offers are short-lived and never reserve assets."""

import asyncio
import math
import time

from . import ledger
from .activities import distance, pos, RANGE
from .store import uid


class Economy:
    def __init__(self, world):
        self.world = world
        self.views = {}
        self.offers = {}
        self.stock = {}
        self.day = -1
        self.actions = {}
        self.last_offer = {}

    @property
    def engine(self):
        return self.world.recovery.store.engine

    def update_stock(self, day, counts):
        if day == self.day and counts == self.stock:
            return
        self.day = day
        self.stock = counts
        for key, view in self.views.items():
            self.views[key] = {
                **view,
                "stock": counts,
                "day": day,
                "completed": view["completed"] if view["day"] == day else 0,
            }

    async def connect(self, actor):
        key = actor.character
        day = int(time.time() // ledger.DAY)
        wallet, counts = await asyncio.to_thread(ledger.load, self.engine, key, day)
        self.update_stock(day, counts)
        self.views[key] = dict(
            **wallet,
            stock=counts,
            goods=ledger.GOODS,
            jobs=ledger.JOBS,
            limit=ledger.LIMIT,
            capacity=ledger.CAPACITY,
            offer=None,
            reply=None,
        )

    def disconnect(self, actor):
        self.clear(actor.character)
        for groups in (self.views, self.actions, self.last_offer):
            groups.pop(actor.character, None)

    def clear(self, key):
        offer = self.offers.get(key)
        if offer:
            for who in (offer["seller"], offer["buyer"]):
                self.offers.pop(who, None)
                self.views[who] = {**self.views[who], "offer": None}

    def nearby(self, seller, buyer):
        online = self.world.social.online
        if (
            seller not in online
            or buyer not in online
            or self.world.social.status(seller, buyer) != "friend"
        ):
            return False
        return (
            online[seller].room == online[buyer].room
            and all(online[k].activity.control == "manual" for k in (seller, buyer))
            and math.dist(pos(online[seller]), pos(online[buyer])) <= 4
        )

    def tick(self):
        stamp = time.time()
        day = int(stamp // ledger.DAY)
        if self.day != day and self.views:
            self.update_stock(day, {k: v["supply"] for k, v in ledger.GOODS.items()})
        for key, offer in list(self.offers.items()):
            if key == offer["seller"] and (
                stamp >= offer["expires"] or not self.nearby(key, offer["buyer"])
            ):
                self.clear(key)

    def propose(self, actor, cmd, stamp):
        key = actor.character
        if cmd.action == "withdraw":
            if key not in self.offers or self.offers[key]["id"] != cmd.ref:
                return False, "报价已失效"
            self.clear(key)
            return True, "报价已取消，没有扣款"
        if not self.nearby(key, cmd.target):
            return False, "请靠近 4 米内的在线好友"
        if self.last_offer.get(key) == cmd.request:
            return False, "请勿重复发送报价"
        if key in self.offers or cmd.target in self.offers:
            return False, "请先处理现有报价"
        if (
            not cmd.price
            or cmd.quantity != 1
            or not self.views[key]["bag"].get(cmd.item)
        ):
            return False, "请选择背包中的一件物品并设置价格"
        offer = dict(
            id=uid(),
            seller=key,
            buyer=cmd.target,
            item=cmd.item,
            price=cmd.price,
            expires=stamp + 45,
            kind=("auto" if actor.autonomous else actor.kind),
        )
        self.last_offer[key] = cmd.request
        for who in (key, cmd.target):
            self.offers[who] = offer
            self.views[who] = {**self.views[who], "offer": offer}
        return True, "已报价，等待好友确认"

    async def act(self, actor, cmd, now, remote=False):
        me = actor.character
        a = actor.activity
        if remote or me not in self.views:
            a.receipt(cmd.request, "仅限已登录的独立角色")
            return
        stamp = time.time()
        self.tick()
        recent = [t for t in self.actions.get(me, []) if now - t < 1]
        self.actions[me] = [*recent, now] if len(recent) < 6 else recent
        if len(recent) >= 6:
            ok, result = False, "操作太快，请稍后再试"
        elif a.control != "manual":
            ok, result = False, "请先接管角色"
        elif cmd.action in ("offer", "withdraw"):
            ok, result = self.propose(actor, cmd, stamp)
        else:
            offer = self.offers.get(me)
            if (
                cmd.action != "accept"
                or not offer
                or offer["id"] != cmd.ref
                or offer["buyer"] != me
            ):
                offer = None
            life = self.world.life
            near = {
                k
                for k, v in life.points.items()
                if not actor.room and distance(actor, v) <= RANGE
            }
            opened = {k for k, v in life.shops.items() if v["open"]}
            ok, result, views, counts = await asyncio.to_thread(
                ledger.transact,
                self.engine,
                me,
                ("auto" if actor.autonomous else actor.kind),
                cmd,
                near,
                opened,
                stamp,
                offer,
            )
            if counts is not None:
                self.update_stock(int(stamp // ledger.DAY), counts)
            for who, view in views.items():
                self.views[who] = {**self.views[who], **view}
            if offer and ok:
                self.clear(me)
                seller = self.world.social.online[offer["seller"]]
                seller.activity.note("好友交易完成，请查看背包")
                if self.world.director:
                    self.world.director.remember(
                        seller,
                        "账本",
                        "售出"
                        + ledger.GOODS[offer["item"]]["name"]
                        + f" · +{offer['price']} 贝币",
                        importance=3,
                    )
                    self.world.director.bond(seller, actor, "完成一笔交易")
                    self.world.director.bond(actor, seller, "完成一笔交易")
        self.views[me] = {
            **self.views[me],
            "reply": dict(request=cmd.request, ok=ok, text=result),
        }
        a.receipt(cmd.request, "已处理" if ok else "未完成")
