"""500 abrupt disconnects on a disposable loopback-only world, never the user's server."""

import asyncio
import json
import math
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import threading
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

ROOT = Path(__file__).resolve().parents[1]
PLACES = ("cafe", "mailbox1", "mailbox2", "bench3", "bench4")


async def receive(ws, uid):
    frame = json.loads(await ws.recv())
    people = [p for p in frame["residents"] if p["uid"] == uid]
    accounts = [p["character_id"] for p in frame["residents"] if p["character_id"]]
    assert len(people) == 1 and len(accounts) == len(set(accounts))
    return dict(me=people[0], **frame["self"])


async def command(ws, uid, op, **fields):
    request = secrets.token_hex(12)
    await ws.send(json.dumps(dict(type=op, request=request, **fields)))
    while True:
        frame = await receive(ws, uid)
        if request in frame["receipts"]:
            return frame


async def enter(client, url):
    while True:
        response = await client.post("/api/tickets", json={"kind": "player"})
        ticket = response.raise_for_status().json()["ticket"]
        ws = await connect(url.replace("http:", "ws:") + "ws/town")
        await ws.send(json.dumps(dict(type="join", v=2, ticket=ticket)))
        try:
            uid = json.loads(await ws.recv())["uid"]
            return ws, uid, await receive(ws, uid)
        except ConnectionClosed as error:
            # Prior connection may still be flushing its final state.
            if not error.rcvd or error.rcvd.code != 1008:
                raise
            await asyncio.sleep(0.1)


async def player(index, place, url):
    samples = []
    offsets = []
    async with httpx.AsyncClient(base_url=url, trust_env=False) as client:
        response = await client.post(
            "/api/auth/register",
            json=dict(username="sample" + str(index), password=secrets.token_hex(16)),
        )
        character = response.raise_for_status().json()["active"]
        ws, uid, _ = await enter(client, url)
        try:

            async def walk_to(point):
                frame = await command(ws, uid, "navigate", place=point)
                async with asyncio.timeout(25):
                    while frame["route"]:
                        frame = await receive(ws, uid)

            start = await command(ws, uid, "economy", action="start", item="mail")
            ref = start["economy"]["job"]["id"]
            await walk_to("cafe")
            await command(ws, uid, "economy", action="pickup", ref=ref)
            await walk_to("post")
            await command(ws, uid, "economy", action="deliver", ref=ref)
            await command(ws, uid, "economy", action="buy", item="card", quantity=2)
            purchase = await command(ws, uid, "economy", action="use", item="card")
            order = purchase["economy"]["history"][0]["order_id"]
            view = await command(ws, uid, "meet", place=place)
            task = view["task"]
            assert task and view["stamps"] == 0
            for i in range(100):
                if i == 20:
                    async with asyncio.timeout(30):
                        while not view["ready"]:
                            view = await receive(ws, uid)
                    view = await command(ws, uid, "interact", place=place, task=task)
                    assert view["stamps"] == 1
                if i >= 20 and i % 5 == 0:
                    target = "bench4" if i % 10 == 0 else "mailbox1"
                    view = await command(ws, uid, "navigate", place=target)
                previous = view["me"]
                ws.transport.abort()
                start = time.perf_counter()
                async with asyncio.timeout(20):
                    ws, uid, view = await enter(client, url)
                    me = view["me"]
                    wallet = view["economy"]
                    assert (wallet["coins"], wallet["energy"], wallet["bag"]) == (
                        6,
                        1,
                        {"card": 1},
                    )
                    assert wallet["history"][0]["order_id"] == order
                    assert (
                        me["character_id"] == character and me["uid"] != previous["uid"]
                    )
                    gap = math.hypot(me["x"] - previous["x"], me["z"] - previous["z"])
                    assert gap < 1.7, (i, gap)
                    offsets.append(gap)
                    if i < 20:
                        assert (
                            view["task"] == task
                            and view["place"] == place
                            and view["stamps"] == 0
                        ), (i, place, view["notice"], view["history"][-1:])
                    else:
                        assert view["task"] is None and view["stamps"] == 1
                        assert view["last_award"]["task"] == task
                        assert view["place"] == target or not view["route"]
                    view = await command(ws, uid, "say", text="ok")
                    assert any(
                        m["uid"] == uid and m["text"] == "ok" for m in view["messages"]
                    ), view["notice"]
                    samples.append(round((time.perf_counter() - start) * 1000, 1))
        finally:
            await ws.close(1000, "leave")
    return samples, offsets


async def run(url):
    async with httpx.AsyncClient(trust_env=False) as http:
        for _ in range(100):
            try:
                if (await http.get(url + "api/health")).is_success:
                    break
            except httpx.ConnectError:
                pass
            await asyncio.sleep(0.1)
    async with asyncio.TaskGroup() as group:
        jobs = [group.create_task(player(i, p, url)) for i, p in enumerate(PLACES)]
    data = sorted(v for job in jobs for v in job.result()[0])
    offsets = [v for job in jobs for v in job.result()[1]]
    stats = dict(
        world="loopback SQLite",
        clients=len(jobs),
        attempts=len(data),
        verified_wallets=len(data),
        within_10s=sum(t <= 10000 for t in data),
        p50_ms=statistics.median(data),
        p95_ms=data[math.ceil(len(data) * 0.95) - 1],
        max_ms=max(data),
        max_position_delta_m=round(max(offsets), 3),
    )
    print(json.dumps(stats, indent=2))
    assert stats["within_10s"] >= 495
    (ROOT / "checks/reconnect-economy.json").write_text(
        json.dumps(stats, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        env = dict(
            os.environ,
            BAY_DB=str(Path(tmp) / "test.sqlite3"),
            DATABASE_URL="",
            REDIS_URL="",
            BAY_GUESTS="0",
        )
        with subprocess.Popen(
            [
                sys.executable,
                "preview.py",
                "--port",
                "0",
                "--no-browser",
                "--stop-on-eof",
            ],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as server:
            try:
                local = server.stdout.readline().decode().split()[2]

                # Uvicorn also writes access logs on stdout. Drain them while
                # the clients reconnect so the subprocess never blocks on the pipe.
                def drain():
                    for _ in server.stdout:
                        pass

                reader = threading.Thread(target=drain, daemon=True)
                reader.start()
                assert local.startswith("http://127.0.0.1:")
                asyncio.run(run(local))
            finally:
                server.stdin.close()
                try:
                    server.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    server.terminate()
                    server.wait()
                    raise
                reader.join()
