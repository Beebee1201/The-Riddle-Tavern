"""Optional cosmetic / discovery service. No BC/1.0 messages pass here."""
from __future__ import annotations

import asyncio
import secrets
import time
from aiohttp import web
from .avatars import normalize

TTL = 35


class Directory:
    def __init__(self):
        self.rooms = {}

    def prune(self):
        now = time.monotonic()
        self.rooms = {k: v for k, v in self.rooms.items() if v["expires"] > now}

    @staticmethod
    def public(room):
        return {k: v for k, v in room.items() if k not in ("token", "expires")}

    def owned(self, request):
        self.prune()
        room = self.rooms.get(request.match_info["rid"])
        supplied = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not room or not secrets.compare_digest(supplied, room["token"]):
            raise web.HTTPForbidden(text="房間已過期或管理憑證無效")
        return room

    async def listing(self, request):
        self.prune()
        return web.json_response({"rooms": [self.public(r) for r in self.rooms.values()]})

    async def create(self, request):
        self.prune()
        if len(self.rooms) >= 500:
            raise web.HTTPServiceUnavailable(text="目錄暫時已滿")
        d = await request.json()
        host, title = d.get("host"), d.get("title")
        port, capacity = d.get("port"), d.get("capacity")
        if (not isinstance(host, str) or not 1 <= len(host) <= 253
                or not isinstance(title, str) or not 1 <= len(title) <= 40
                or type(port) is not int or not 1 <= port <= 65535
                or type(capacity) is not int or not 2 <= capacity <= 6):
            raise web.HTTPBadRequest(text="房間資料格式錯誤")
        rid, token = secrets.token_hex(12), secrets.token_urlsafe(32)
        room = {"id": rid, "title": title, "host": host, "port": port, "capacity": capacity,
                "count": 0, "phase": "LOBBY", "game_id": None, "roster": [], "avatars": {},
                "token": token, "expires": time.monotonic() + TTL}
        self.rooms[rid] = room
        return web.json_response({"room": self.public(room), "token": token}, status=201)

    async def update(self, request):
        room = self.owned(request)
        d = await request.json()
        if d.get("phase") not in ("LOBBY", "COMMIT", "PLAY", "END", "OVER"):
            raise web.HTTPBadRequest(text="房間階段錯誤")
        roster = d.get("roster", [])
        if not isinstance(roster, list) or len(roster) > 6 or not all(
                isinstance(p, dict) and isinstance(p.get("id"), str)
                and isinstance(p.get("name"), str) for p in roster):
            raise web.HTTPBadRequest(text="玩家清單錯誤")
        room.update(phase=d["phase"], game_id=d.get("game_id"), roster=roster,
                    count=len(roster), expires=time.monotonic() + TTL)
        ids = {p["id"] for p in roster}
        room["avatars"] = {k: v for k, v in room["avatars"].items() if k in ids}
        return web.json_response({"room": self.public(room)})

    async def detail(self, request):
        self.prune()
        room = self.rooms.get(request.match_info["rid"])
        if not room:
            raise web.HTTPNotFound(text="房間已關閉")
        return web.json_response({"room": self.public(room)})

    async def remove(self, request):
        room = self.owned(request)
        del self.rooms[room["id"]]
        return web.json_response({"ok": True})

    async def avatar(self, request):
        """Cosmetic claims are untrusted; never used for game identity / scoring."""
        self.prune()
        room = self.rooms.get(request.match_info["rid"])
        if not room:
            raise web.HTTPNotFound()
        d = await request.json()
        pid = d.get("player_id")
        if not any(p["id"] == pid and p["name"] == d.get("name") for p in room["roster"]):
            raise web.HTTPConflict(text="等待房主同步玩家清單")
        room["avatars"][pid] = normalize(d.get("avatar"))
        return web.json_response({"ok": True})

    def app(self):
        app = web.Application(client_max_size=32768)
        async def health(request):
            return web.json_response({"ok": True, "service": "bc-directory"})
        app.add_routes([
            web.get("/health", health),
            web.get("/rooms", self.listing), web.post("/rooms", self.create),
            web.get("/rooms/{rid}", self.detail), web.patch("/rooms/{rid}", self.update),
            web.delete("/rooms/{rid}", self.remove), web.post("/rooms/{rid}/avatar", self.avatar),
        ])
        return app


def run(args):
    print(f"Room directory: http://{args.host}:{args.port}", flush=True)
    web.run_app(Directory().app(), host=args.host, port=args.port, print=None)
