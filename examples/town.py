"""Sequential asyncio Agent client. Commands wait for an authoritative receipt."""

import asyncio
import json
import math
from uuid import uuid4

from websockets.asyncio.client import connect


class TownAgent:
    def __init__(self, url, admission, *, attach=False):
        self.url = url
        self.join = {**admission, **({"attach": True} if attach else {})}

    async def __aenter__(self):
        self.social_state = None
        self.economy_state = None
        self.home_state = None
        self.ws = await connect(self.url)
        try:
            await self.ws.send(json.dumps(self.join))
            welcome = json.loads(await self.ws.recv())
            self.uid = welcome["uid"]
            self.places = welcome["places"]
            return self
        except BaseException:
            await self.ws.close()
            raise

    async def __aexit__(self, *exc):
        await self.ws.close()

    async def observe(self, radius=10):
        state = json.loads(await self.ws.recv())
        if "social" in state["self"]:
            self.social_state = state["self"]["social"]
        if "economy" in state["self"]:
            self.economy_state = state["self"]["economy"]
        if "home" in state["self"]:
            self.home_state = state["self"]["home"]
        self.task = state["self"].get("task")
        me = next(p for p in state["residents"] if p["uid"] == self.uid)

        def nearby(p):
            return (
                not p.get("hidden")
                and math.hypot(p["x"] - me["x"], p["z"] - me["z"]) <= radius
            )

        return dict(
            me=me,
            life=state.get("life"),
            people=[p for p in state["residents"] if p != me and nearby(p)],
            places=[] if me.get("indoor") else [p for p in self.places if nearby(p)],
            **{
                **state["self"],
                "home": self.home_state,
                "social": self.social_state,
                "economy": self.economy_state,
            },
        )

    async def command(self, op, **fields):
        request = uuid4().hex
        await self.ws.send(json.dumps(dict(type=op, request=request, **fields)))
        async with asyncio.timeout(10):
            while True:
                state = await self.observe()
                if request in state["receipts"]:
                    return state["receipts"][request]

    async def social(self, action, target=None, **fields):
        return await self.command("social", action=action, target=target, **fields)

    async def home(self, action, **fields):
        return await self.command("home", action=action, **fields)

    async def economy(self, action, request=None, **fields):
        """Send one operation. Reuse request on retry, including after reconnect."""
        request = request or uuid4().hex
        await self.ws.send(
            json.dumps(dict(type="economy", action=action, request=request, **fields))
        )
        async with asyncio.timeout(10):
            while True:
                state = await self.observe()
                if not state["economy"]:
                    raise RuntimeError("An independent logged-in character is required")
                reply = state["economy"]["reply"]
                if reply and reply["request"] == request:
                    return reply

    async def navigate(self, place=None, *, x=None, z=None):
        return await self.command("navigate", place=place, x=x, z=z)

    async def meet(self, place="cafe", partner=None):
        return await self.command("meet", place=place, partner=partner)

    async def interact(self, place, task=None):
        return await self.command(
            "interact", place=place, task=task or getattr(self, "task", None)
        )

    async def say(self, text):
        return await self.command("say", text=text)

    async def talk(self, npc, choice):
        return await self.command("talk", npc=npc, choice=choice)

    async def counter(self, place):
        return await self.command("counter", place=place)

    async def wave(self):
        return await self.command("emote")

    async def cancel(self):
        return await self.command("cancel")


async def visit_home(url, admission):
    """Take a short trip without changing any furnishings or accepting visits."""
    async with TownAgent(url, admission) as bot, asyncio.timeout(65):
        state = await bot.observe()
        if not state["home"] or state["meeting"] or state["route"]:
            raise RuntimeError("An idle independent character is required")
        await bot.home("ride")
        # Narrow streets can prevent mounting. Walking works there too.
        await bot.home("go")
        while (await bot.observe())["route"]:
            pass
        result = await bot.home("enter")
        state = await bot.observe()
        if (
            not state["me"]["indoor"]
            or state["home"]["owner"] != state["me"]["character_id"]
        ):
            raise RuntimeError(result)
        print("Arrived home, layout revision", state["home"]["revision"], flush=True)
        await bot.wave()
        await asyncio.sleep(2)
        result = await bot.home("exit")
        if (await bot.observe())["me"]["indoor"]:
            raise RuntimeError(result)
        print("Back outside", flush=True)


async def work(url, admission, key):
    """Resume or complete one delivery without buying or transferring anything."""
    async with TownAgent(url, admission) as bot, asyncio.timeout(100):
        wallet = (await bot.observe())["economy"]
        if not wallet:
            raise RuntimeError("Economy unavailable")
        if not wallet["job"]:
            reply = await bot.economy("start", item=key)
            if not reply["ok"]:
                raise RuntimeError(reply["text"])
            wallet = bot.economy_state
        job = wallet["job"]
        spec = wallet["jobs"][job["key"]]
        for op, point in (("pickup", "start"), ("deliver", "end")):
            if op == "pickup" and job["picked"]:
                continue
            await asyncio.sleep(0.25)
            await bot.navigate(spec[point])
            while (await bot.observe())["route"]:
                pass
            reply = await bot.economy(op, ref=job["id"])
            if not reply["ok"]:
                raise RuntimeError(reply["text"])
        print("Delivery complete, balance", bot.economy_state["coins"], flush=True)


async def teammate(url, admission, leader):
    """Join this character's team and complete one shared assignment."""
    async with TownAgent(url, admission) as agent, asyncio.timeout(180):
        print("Waiting for team invitation", flush=True)
        joined = False
        task = None
        while True:
            state = await agent.observe()
            view = state["social"]
            if not view:
                raise ValueError("An independent signed-in character is required")
            if not joined:
                if leader not in view["invites"]:
                    continue
                if await agent.social("join", leader) != "已加入小队":
                    raise RuntimeError("Unable to join this team")
                joined = True
                print("Joined team", flush=True)
            elif task and (state["last_award"] or {}).get("task") == task:
                print("Team stamp received", flush=True)
                return
            elif not view["team"] or view["team"][0] != leader:
                raise RuntimeError("Team disbanded")
            elif not task and state["coop"] and state["invitation"]:
                task = state["task"]
                await agent.meet(state["place"], state["invitation"])
            elif task:
                if state["task"] != task:
                    raise RuntimeError("Commission cancelled")
                if state["ready"] and not state["signed"]:
                    await agent.interact(state["place"], task)


async def outing(url, admission, attach=False, wait=False):
    async with TownAgent(url, admission, attach=attach) as agent:
        async with asyncio.timeout(120):
            current = await agent.observe()
            if current["meeting"] and not current["invitation"]:
                print("Resuming", current["task"], flush=True)
            elif wait or current["invitation"]:
                print("Waiting for invitation", flush=True)
                while True:
                    view = await agent.observe()
                    if view["invitation"]:
                        print(
                            await agent.meet(view["place"], view["invitation"]),
                            flush=True,
                        )
                        break
            else:
                print(await agent.meet(), flush=True)
            while True:
                view = await agent.observe()
                if view["ready"]:
                    print(await agent.interact(view["place"]), flush=True)
                    break
                if not view["meeting"]:
                    print(view["notice"], flush=True)
                    break
