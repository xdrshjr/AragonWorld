"""Run a real-time isolated town with zero browser connections. Default uses a fake model."""

import argparse
import asyncio
import json
import random
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import httpx
import sqlalchemy as sa

from backend import agency_store as db
from backend.brain import secret
from backend.common import catalog
from backend.director import Director
from backend.recovery import Recovery
from backend.store import ProfileStore, entries
from backend.world import World
from checks.test_autonomy import seed


async def simulate_model(*args, **kwargs):
    payload = json.loads(kwargs["json"]["messages"][1]["content"])
    await asyncio.sleep(0.03)
    if "peer" in payload:
        decision = {"text": "海边有风，一起去散步吗？"}
    elif payload.get("places"):
        decision = {
            "goal": "逛街",
            "reason": "散心",
            "action": "visit",
            "target": random.choice(list(payload["places"])),
        }
    else:
        decision = {"goal": "休息", "reason": "累了", "action": "rest"}
    return httpx.Response(
        200,
        request=httpx.Request("POST", "https://mock.invalid"),
        json={
            "choices": [{"message": {"content": json.dumps(decision)}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 40},
        },
    )


async def run(args):
    random.seed(902)
    with tempfile.TemporaryDirectory() as root:
        store = ProfileStore(Path(root) / "soak.db")
        w = World(catalog())
        w.recovery = Recovery(w, store)
        w.brain.key = secret() if args.live else "simulator"
        if not w.brain.key:
            raise ValueError("Model unavailable")
        keys = seed(store, w, 24)
        for k in keys:
            db.save_policy(
                store.engine,
                k,
                db.Policy(
                    enabled=True,
                    work=True,
                    chat=True,
                    meet=True,
                    friends=True,
                    visit=True,
                    buy=True,
                    trade=True,
                    daily=12,
                    reserve=5,
                ),
            )
        db.control(
            store.engine,
            {"username": "soak"},
            db.Options(
                models=True,
                dayCost=args.budget,
                inputPrice=args.input_price,
                outputPrice=args.output_price,
            ),
        )
        d = w.director = Director(w)
        await d.start()
        with (
            nullcontext()
            if args.live
            else patch("backend.autonomy.httpx.AsyncClient.post", simulate_model)
        ):
            tasks = [asyncio.create_task(w.simulate()), asyncio.create_task(d.run())]
            start = time.monotonic()
            try:
                while True:
                    await asyncio.sleep(
                        min(
                            args.interval,
                            max(0, start + args.seconds - time.monotonic()),
                        )
                    )
                    elapsed = time.monotonic() - start
                    for task in tasks:
                        if task.done():
                            task.result()
                            raise AssertionError("task stopped")
                    async with w.lock:
                        await d.flush()
                        actors = d.actors()
                        assert len(actors) == 30 and len(w.residents) == 24
                        assert all(
                            p.autonomous and not p.session for p in actors.values()
                        )
                        assert all(
                            w.housing.space(p).free(p.x, p.z) for p in actors.values()
                        )
                        stale = [
                            k for k, m in d.minds.items() if db.now() - m.changed > 300
                        ]
                        stats = db.metrics(store.engine)
                        with store.engine.connect() as c:
                            events = dict(
                                c.execute(
                                    sa.select(
                                        db.events.c.owner, sa.func.count()
                                    ).group_by(db.events.c.owner)
                                ).all()
                            )
                            links = c.scalar(
                                sa.select(sa.func.count()).select_from(db.relations)
                            )
                            spend = max(db.spent(c, k, db.now()) for k in keys)
                            npc_spent = max(db.spent(c, k, db.now()) for k in d.locals)
                            covered = list(
                                c.scalars(
                                    sa.select(db.usage.c.owner)
                                    .distinct()
                                    .where(
                                        db.usage.c.status == "ok",
                                        db.usage.c.owner.in_(d.locals.keys()),
                                    )
                                )
                            )
                            jobs = c.scalar(
                                sa.select(sa.func.count())
                                .select_from(entries)
                                .where(
                                    entries.c.ok,
                                    entries.c.action == "deliver",
                                    entries.c.character.in_(d.locals.keys()),
                                )
                            )
                            trades = c.scalar(
                                sa.select(sa.func.count())
                                .select_from(entries)
                                .where(entries.c.ok)
                            )
                        summary = dict(
                            elapsed=round(elapsed, 1),
                            target=args.seconds,
                            model="live" if args.live else "mock",
                            actors=len(actors),
                            active=len(events),
                            events=sum(events.values()),
                            links=links,
                            stale=stale,
                            ledger=trades,
                            maxSpent=spend,
                            npcMaxSpent=npc_spent,
                            npcJobs=jobs,
                            modelNPCs=sorted(covered),
                            calls=stats["calls"],
                            failed=stats["failed"],
                            cost=stats["cost"],
                        )
                        print(json.dumps(summary), flush=True)
                        assert (
                            not stale
                            and stats["calls"] <= 600
                            and spend <= 12
                            and npc_spent <= 60
                        )
                        if elapsed >= args.seconds:
                            if args.seconds >= 120:
                                assert len(events) == 30 and links
                            print("PASS", args.seconds, "seconds", flush=True)
                            break
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await d.close()
                store.engine.dispose()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--seconds", type=int, default=86400)
    cli.add_argument("--interval", type=int, default=60)
    cli.add_argument("--live", action="store_true")
    for key in ("budget", "input-price", "output-price"):
        cli.add_argument("--" + key, type=float)
    args = cli.parse_args()
    if args.live and not all((args.budget, args.input_price, args.output_price)):
        cli.error("Live runs require explicit budget and both prices")
    if not args.live:
        args.budget, args.input_price, args.output_price = 100, 1, 1
    asyncio.run(run(args))
