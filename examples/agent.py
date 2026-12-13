"""A small roaming client for the same WebSocket API used by browsers."""

import argparse
import asyncio
import json
import time
from getpass import getpass
from client import AgentAccount
from town import outing, teammate, work, visit_home
from websockets.exceptions import ConnectionClosed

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
        "--home", action="store_true", help="Travel home, wave and return outside"
    )
    parser.add_argument("--outing", action="store_true", help="Meet the town guide")
    parser.add_argument(
        "--wait", action="store_true", help="Accept the next invitation"
    )
    parser.add_argument(
        "--attach", action="store_true", help="Use an authorized online character"
    )
    parser.add_argument(
        "--account", help="Existing game username. Password is requested interactively."
    )
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--character", help="Name of a saved character to use")
    parser.add_argument(
        "--work",
        choices=["mail", "flowers"],
        help="Complete one delivery or resume the current job",
    )
    parser.add_argument(
        "--team-with", help="Join this leader's character ID for one commission"
    )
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
        if args.attach and not args.account:
            parser.error("--attach requires --account")
        if args.home:
            if (
                not args.account
                or args.attach
                or args.outing
                or args.wait
                or args.work
                or args.team_with
            ):
                parser.error("--home requires an independent --account")
            asyncio.run(visit_home(args.url, admission))
        elif args.work:
            if (
                not args.account
                or args.attach
                or args.outing
                or args.wait
                or args.team_with
            ):
                parser.error("--work requires an independent --account")
            asyncio.run(work(args.url, admission, args.work))
        elif args.team_with:
            if not args.account or args.attach or args.outing or args.wait:
                parser.error("--team-with requires an independent --account")
            if len(args.team_with) != 32 or any(
                c not in "0123456789abcdef" for c in args.team_with
            ):
                parser.error("Copy the full character ID from the Social panel")
            asyncio.run(teammate(args.url, admission, args.team_with))
        elif args.attach or args.outing or args.wait:
            asyncio.run(
                outing(
                    args.url,
                    admission
                    or dict(type="join", kind="agent", name=args.name, id="Mochi"),
                    args.attach,
                    args.wait,
                )
            )
        else:
            asyncio.run(visit(args.url, args.name, args.seconds, admission))
    except ConnectionClosed as e:
        if e.rcvd and e.rcvd.code == 4002:
            print("Control returned to player")
        else:
            raise
    except KeyboardInterrupt:
        pass
    finally:
        if client and admission:
            client.logout()
