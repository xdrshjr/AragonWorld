"""Reference client for the v2 Agent admission flow. No game account is bundled."""

from http.cookiejar import CookieJar
import json
from urllib.request import build_opener, HTTPCookieProcessor, Request


class AgentAccount:
    def __init__(self, api):
        self.api = api.rstrip("/")
        self.http = build_opener(HTTPCookieProcessor(CookieJar()))

    def post(self, path, payload, timeout=30):
        request = Request(
            self.api + "/api/" + path,
            json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.http.open(request, timeout=timeout) as response:
            return json.load(response)

    def login(self, username, password):
        return self.post(
            "auth/login",
            dict(username=username, password=password),
            timeout=45,
        )

    def admission(self, character_id=None):
        grant = self.post(
            "tickets",
            dict(kind="agent", character_id=character_id),
            timeout=30,
        )
        return dict(type="join", v=grant["v"], ticket=grant["ticket"])

    def logout(self):
        self.post("auth/logout", {})
