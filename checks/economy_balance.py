"""Synthetic demand through the actual ledger. No human playtest data or model calls."""

import json
from pathlib import Path
from unittest.mock import patch

from backend import ledger
from backend.store import ProfileStore, users, characters, wallets
from backend.models import EconomyCommand

ROOT = Path(__file__).resolve().parents[1]


def simulate(first):
    db = ProfileStore("sqlite:///:memory:")
    roles = {"player": 16, "agent": 8}
    jobs = {"player": 4, "agent": 12}
    orders = [first, "agent" if first == "player" else "player"]
    days = 7
    stats = {role: dict(requested=0, bought=0, wages=0, balance=0) for role in roles}
    with db.engine.begin() as c:
        for role, n in roles.items():
            for i in range(n):
                key = f"{role}{i}"
                c.execute(
                    users.insert().values(
                        id=key, username=key, hash="unused", created=0
                    )
                )
                c.execute(
                    characters.insert().values(
                        id=key, owner=key, payload="{}", created=0
                    )
                )

    def process(key, role, stamp, action, **fields):
        cmd = EconomyCommand(
            type="economy", request=f"{action}-{stamp}", action=action, **fields
        )
        return ledger.transact(
            db.engine, key, role, cmd, {"cafe", "post", "florist"}, {"florist"}, stamp
        )

    for d in range(days):
        for group, role in enumerate(orders):
            s = stats[role]
            for i in range(roles[role]):
                key = f"{role}{i}"
                stamp = (d + 1) * ledger.DAY + 1000 + group * 480
                count = jobs[role]
                for cycle in range(count):
                    tick = stamp + cycle * 30
                    ok, _, views, _ = process(key, role, tick, "start", item="mail")
                    assert ok
                    ref = views[key]["job"]["id"]
                    assert process(key, role, tick + 8, "pickup", ref=ref)[0]
                    ok, _, views, _ = process(key, role, tick + 15, "deliver", ref=ref)
                    assert ok
                    s["wages"] += views[key]["history"][0]["amount"]
                amount = 2 if role == "agent" else 1
                s["requested"] += amount
                t = stamp + 400
                ok, why, _, _ = process(
                    key, role, t, "buy", item="daisy", quantity=amount
                )
                if ok:
                    s["bought"] += amount
                    assert process(
                        key, role, t + 1, "use", item="daisy", quantity=amount
                    )[0]
                else:
                    assert "库存" in why
    with db.engine.connect() as c:
        for row in c.execute(wallets.select()):
            role = "agent" if row.character.startswith("agent") else "player"
            stats[role]["balance"] += row.coins
    db.engine.dispose()
    for s in stats.values():
        assert s["balance"] == s["wages"] - s["bought"] * ledger.GOODS["daisy"]["price"]
    stats["agent_balance_share"] = round(
        stats["agent"]["balance"] / sum(s["balance"] for s in stats.values()), 4
    )
    return stats


if __name__ == "__main__":
    with patch.dict(ledger.GOODS["daisy"], supply=16):
        baseline = dict(player_first=simulate("player"), agent_first=simulate("agent"))
    results = dict(
        scenario="Synthetic, seven town days, 16 light and 8 intensive accounts",
        baseline_supply_16=baseline,
        daily_supply=ledger.GOODS["daisy"]["supply"],
        player_first=simulate("player"),
        agent_first=simulate("agent"),
    )
    text = json.dumps(results, indent=2)
    (ROOT / "checks" / "economy-balance.json").write_text(text + "\n", encoding="utf8")
    print(text)
