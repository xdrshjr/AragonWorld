"""A small roaming client for the same WebSocket API used by browsers."""

import argparse
import asyncio
import json
import time
from getpass import getpass
from client import AgentAccount

from websockets.asyncio.client import connect


async def visit(url, name, seconds, admission=None):
    async with connect(url) as ws:
        await ws.send(
            json.dumps(
                admission or dict(type="join", kind="agent", name=name, id="Mochi")
            )
        )
        uid = json.loads(await ws.recv())["uid"]
        print("Joined", uid, flush=True)
        start, last = time.monotonic(), -1
        async for message in ws:
            now = time.monotonic() - start
            if seconds and now >= seconds:
                break
            residents = json.loads(message)["residents"]
            me = next(p for p in residents if p["uid"] == uid)
            if int(now) != last:
                print(
                    f"{len(residents)} online | x={me['x']} z={me['z']} {me['action']}",
                    flush=True,
                )
                last = int(now)
            # Walk east, face the street and wave, then retrace the route.
            phase = now % 10
            x = 1 if phase < 2.4 else -1 if 5 <= phase < 7.4 else 0
            await ws.send(json.dumps(dict(type="input", x=x, wave=2.4 <= phase < 2.6)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws/town")
    parser.add_argument("--name", default="小橘")
    parser.add_argument(
        "--account", help="Existing game username. Password is requested interactively."
    )
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--character", help="Name of a saved character to use")
    parser.add_argument(
        "--seconds", type=float, default=0, help="Use 0 to stay until Ctrl+C"
    )
    args = parser.parse_args()
    client = None
    admission = None
    try:
        if args.account:
            client = AgentAccount(args.api)
            user = client.login(args.account, getpass("Password: "))
            chosen = user["active"]
            if args.character:
                matches = [
                    x
                    for x in user["characters"]
                    if x["profile"]["name"] == args.character
                ]
                if len(matches) != 1:
                    raise SystemExit("Choose a unique saved character name")
                chosen = matches[0]["character_id"]
            admission = client.admission(chosen)
        asyncio.run(visit(args.url, args.name, args.seconds, admission))
    except KeyboardInterrupt:
        pass
    finally:
        if client and admission:
            client.logout()
