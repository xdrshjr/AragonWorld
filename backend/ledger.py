"""Authoritative assets. All amounts are whole, in-game coins."""

import time

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .store import entries, stock, uid, wallets, SYSTEM_OWNER

DAY = 2880
JOBS = {
    "mail": dict(title="海盐咖啡订单", start="cafe", end="post", pay=12),
    "flowers": dict(title="集市鲜花配送", start="florist", end="market", pay=24),
}
# Each shift must visit two distinct, reachable interaction points.
PROFESSIONS = {
    "barista": ("咖啡师", "制作咖啡并送到邮局", "cafe", "post", 12),
    "florist": ("花艺师", "扎好花束送往集市", "florist", "market", 24),
    "clerk": ("邮局职员", "分拣邮包并投递到街区", "post", "mailbox1", 18),
    "vendor": ("市场商贩", "整理果摊并给咖啡馆补货", "market", "cafe", 18),
    "courier": ("邮递员", "收取街区信件并送往邮局", "mailbox2", "post", 18),
    "collector": (
        "明信片收藏家",
        "收集明信片并送往花店展出",
        "mailbox1",
        "florist",
        18,
    ),
}
SHIFTS = {
    k: dict(title=title, start=start, end=end, pay=pay)
    for k, (_, title, start, end, pay) in PROFESSIONS.items()
}
GOODS = {
    "card": dict(
        name="风景明信片", shop="post", price=3, energy=1, supply=60, kiosk=True
    ),
    "fruit": dict(name="蜜桃", shop="market", price=5, energy=2, supply=32),
    "latte": dict(name="海盐拿铁", shop="cafe", price=7, energy=3, supply=24),
    "daisy": dict(name="雏菊花束", shop="florist", price=9, energy=4, supply=32),
}
LIMIT = 12
CAPACITY = 24
PUBLIC_COLUMNS = [col for col in entries.c if col.name not in ("request", "payload")]


class Decline(Exception):
    pass


def require(valid, reason):
    if not valid:
        raise Decline(reason)


def inventory(c, day):
    counts = {k: v["supply"] for k, v in GOODS.items()}
    counts.update(
        dict(
            c.execute(
                sa.select(stock.c.item, stock.c.remaining).where(stock.c.day == day)
            ).all()
        )
    )
    return counts


def wallet(c, key, day):
    row = (
        c.execute(sa.select(wallets).where(wallets.c.character == key))
        .mappings()
        .first()
    )
    if row:
        state = dict(row)
    else:
        state = dict(
            character=key, coins=0, energy=0, job=None, bag={}, completed=0, day=day
        )
    if state["day"] != day:
        state.update(day=day, completed=0)
    return state


def view(c, key, day):
    data = wallet(c, key, day)
    data["history"] = [
        dict(r)
        for r in c.execute(
            sa.select(*PUBLIC_COLUMNS)
            .where(entries.c.character == key)
            .order_by(entries.c.id.desc())
            .limit(12)
        ).mappings()
    ]
    return data


def load(engine, key, day):
    with engine.connect() as c:
        return view(c, key, day), inventory(c, day)


def add_item(state, item, n):
    bag = state["bag"].copy()
    require(bag.get(item, 0) + n >= 0, "背包里没有足够的物品")
    require(sum(bag.values()) + n <= CAPACITY, "背包空间不足")
    bag[item] = bag.get(item, 0) + n
    if not bag[item]:
        del bag[item]
    state["bag"] = bag


def apply(c, insert, cmd, state, near, opened, offer, seller):
    op, item, n = cmd.action, cmd.item, cmd.quantity
    job = state["job"]
    if op == "start":
        require(not job, "请先完成或取消当前工作")
        if item in SHIFTS:
            from .agency_store import policies, get

            policy = get(c, policies, state["character"], {})
            require(policy.get("profession") == item, "请选择当前职业")
        else:
            require(item in JOBS, "请选择工作")
        require(state["completed"] < LIMIT, "今日工作已达上限")
        state["job"] = dict(id=uid(), key=item, picked=False)
        if item in SHIFTS:
            state["job"]["start"] = policy["workplace"]
        return "已接单 · " + (JOBS | SHIFTS)[item]["title"]
    if op in ("pickup", "deliver", "cancel"):
        require(job and job["id"] == cmd.ref, "工作单已结束或已变更")
        spec = (JOBS | SHIFTS)[job["key"]]
        if op == "cancel":
            state["job"] = None
            return "工作已取消，包裹已退回"
        if op == "pickup":
            require(not job["picked"], "已经取过件")
            require(job.get("start", spec["start"]) in near, "请先到达取件点")
            state["job"] = {**job, "picked": True}
            return "已取件，请前往收件点"
        require(job["picked"], "请先取件")
        require(spec["end"] in near, "请靠近收件点")
        require(state["completed"] < LIMIT, "今日工作已达上限")
        boost = int(state["energy"] > 0)
        wage = spec["pay"] + 2 * boost
        state.update(
            job=None,
            coins=state["coins"] + wage,
            energy=state["energy"] - boost,
            completed=state["completed"] + 1,
        )
        return f"{spec['title']} · 工资 +{wage} 贝币"
    if op == "accept":
        require(offer and seller, "报价已失效")
        item = offer["item"]
        price = offer["price"]
        require(state["coins"] >= price, "贝币不足")
        add_item(seller, item, -1)
        add_item(state, item, 1)
        seller["coins"] += price
        state["coins"] -= price
        return f"从好友购入{GOODS[item]['name']} · −{price} 贝币"
    require(item in GOODS, "找不到该商品")
    good = GOODS[item]
    if op == "use":
        gain = good["energy"] * n
        require(state["energy"] + gain <= 12, "活力上限为 12，请先完成配送")
        add_item(state, item, -n)
        state["energy"] += gain
        return f"{good['name']} × {n} · 活力 +{gain}"
    require(op == "buy", "未知操作")
    require(good["shop"] in near, "请先走到售卖点")
    require(good.get("kiosk") or good["shop"] in opened, "这家店已经打烊")
    cost = good["price"] * n
    require(state["coins"] >= cost, "贝币不足，去工作赚取报酬吧")
    add_item(state, item, n)
    c.execute(
        insert(stock)
        .values(day=state["day"], item=item, remaining=good["supply"])
        .on_conflict_do_nothing(index_elements=["day", "item"])
    )
    result = c.execute(
        stock.update()
        .where(
            stock.c.day == state["day"], stock.c.item == item, stock.c.remaining >= n
        )
        .values(remaining=stock.c.remaining - n)
    )
    require(result.rowcount == 1, "今日库存不足，明天再来吧")
    state["coins"] -= cost
    return f"买到{good['name']} × {n} · −{cost} 贝币"


def authorize(c, key, permission, cost, stamp):
    from . import agency_store as store
    from .store import users, characters

    cfg = store.get(c, store.settings, "world")
    policy = c.scalar(
        sa.select(store.policies.c.value)
        .where(store.policies.c.id == key)
        .with_for_update()
    )
    active = c.scalar(
        sa.select(users.c.id)
        .join(characters, characters.c.owner == users.c.id)
        .where(
            characters.c.id == key, (~users.c.disabled | (users.c.id == SYSTEM_OWNER))
        )
    )
    require(
        active
        and policy
        and policy["enabled"]
        and policy[permission]
        and not cfg["stopped"]
        and key not in cfg["paused"],
        "未授权自动操作",
    )
    if cost:
        require(store.spent(c, key, stamp) + cost <= policy["daily"], "已达托管预算")
        require(
            c.scalar(sa.select(wallets.c.coins).where(wallets.c.character == key))
            - cost
            >= policy["reserve"],
            "需要保留余额",
        )


def transact(engine, key, kind, cmd, near, opened, stamp, offer=None):
    """Acquire wallets in a consistent order, then conditionally debit stock.
    A replay reads the original outcome without applying changes again.
    """
    day = int(stamp // DAY)
    insert = sqlite_insert if engine.dialect.name == "sqlite" else pg_insert
    keys = sorted({key, offer["seller"]} if offer else {key})
    payload = cmd.model_dump_json()
    with engine.begin() as c:
        if engine.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN IMMEDIATE")
        for who in keys:
            c.execute(
                insert(wallets)
                .values(character=who, day=day)
                .on_conflict_do_nothing(index_elements=["character"])
            )
            c.execute(
                sa.select(wallets.c.character)
                .where(wallets.c.character == who)
                .with_for_update()
            ).one()
        old = (
            c.execute(
                sa.select(entries).where(
                    entries.c.character == key, entries.c.request == cmd.request
                )
            )
            .mappings()
            .first()
        )
        if old:
            if old["payload"] != payload:
                return False, "请求编号已用于其他操作", {}, None
            return old["ok"], old["result"], {}, None
        before = {who: wallet(c, who, day) for who in keys}
        after = {who: dict(v) for who, v in before.items()}
        seller = offer["seller"] if offer else None
        try:
            if kind == "auto":
                require(
                    cmd.action
                    in ("start", "pickup", "deliver", "buy", "use", "accept"),
                    "未授权自动操作",
                )
                cost = (
                    offer["price"]
                    if offer
                    else GOODS.get(cmd.item, {}).get("price", 0) * cmd.quantity
                    if cmd.action == "buy"
                    else 0
                )
                permission = (
                    "trade"
                    if cmd.action == "accept"
                    else "buy"
                    if cmd.action in ("buy", "use")
                    else "work"
                )
                authorize(c, key, permission, cost, stamp)
            if seller and offer["kind"] == "auto":
                authorize(c, seller, "trade", 0, stamp)
            result = apply(
                c, insert, cmd, after[key], near, opened, offer, after.get(seller)
            )
            ok = True
        except Decline as reason:
            ok, result = False, str(reason)
            after = {key: before[key]}
        order = uid()
        for who, state in after.items():
            initial = before[who]
            item = offer["item"] if offer else cmd.item if cmd.item in GOODS else None
            amount = state["coins"] - initial["coins"]
            qty = state["bag"].get(item, 0) - initial["bag"].get(item, 0)
            if ok:
                c.execute(
                    wallets.update().where(wallets.c.character == who).values(**state)
                )
            selling = who == seller
            c.execute(
                entries.insert().values(
                    order_id=order,
                    character=who,
                    kind=offer["kind"] if selling else kind,
                    request=("sale:" + offer["id"]) if selling else cmd.request,
                    payload=payload if not selling else "",
                    created=int(stamp),
                    action="sell" if selling else cmd.action,
                    ok=ok,
                    result=f"向好友售出{GOODS[item]['name']} · +{amount} 贝币"
                    if selling
                    else result,
                    amount=amount,
                    balance=state["coins"],
                    item=item,
                    quantity=qty,
                    energy=state["energy"] - initial["energy"],
                )
            )
        return (
            ok,
            result,
            {who: view(c, who, day) for who in after},
            inventory(c, day) if cmd.action == "buy" else None,
        )


def overview(engine, order=""):
    day = int(time.time() // DAY)
    with engine.connect() as c:
        counts = inventory(c, day)
        dist = c.execute(
            sa.select(
                sa.func.count(),
                sa.func.sum(wallets.c.coins),
                sa.func.max(wallets.c.coins),
            )
        ).one()
        stats = (
            c.execute(
                sa.select(
                    entries.c.kind,
                    entries.c.action,
                    entries.c.ok,
                    sa.func.count().label("total"),
                    sa.func.sum(entries.c.amount).label("amount"),
                )
                .where(entries.c.created >= day * DAY)
                .group_by(entries.c.kind, entries.c.action, entries.c.ok)
            )
            .mappings()
            .all()
        )
        query = sa.select(*PUBLIC_COLUMNS)
        if order:
            query = query.where(entries.c.order_id == order.strip())
        return dict(
            holders=dist[0],
            coins=dist[1] or 0,
            richest=dist[2] or 0,
            goods=GOODS,
            stock=counts,
            stats=[dict(s) for s in stats],
            entries=[
                dict(v)
                for v in c.execute(
                    query.order_by(entries.c.id.desc()).limit(80)
                ).mappings()
            ],
        )
