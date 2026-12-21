"""Optional cosmetic / discovery service. No BC/1.0 messages pass here."""
from __future__ import annotations

import asyncio
import secrets
import time
from aiohttp import web, WSMsgType
from .avatars import normalize
from .walking import spawn, valid_move

TTL = 35


class Directory:
    def __init__(self):
        self.rooms = {}
        self.walk_sessions = {}
        self.walk_clocks = {}

    def prune(self):
        now = time.monotonic()
        self.rooms = {k: v for k, v in self.rooms.items() if v["expires"] > now}
        for rid in list(self.walk_sessions):
            if rid not in self.rooms:
                for ws in self.walk_sessions.pop(rid).values():
                    asyncio.create_task(ws.close(code=1001))
        self.walk_clocks = {key: value for key, value in self.walk_clocks.items() if key[0] in self.rooms}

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
                "count": 0, "phase": "LOBBY", "game_id": None, "roster": [], "avatars": {}, "positions": {},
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
        changed = room["phase"] != d["phase"] or room["roster"] != roster
        room.update(phase=d["phase"], game_id=d.get("game_id"), roster=roster,
                    count=len(roster), expires=time.monotonic() + TTL)
        # 房主同步的名單決定哪些玩家仍能保有造型、位置和走動連線。
        ids = {p["id"] for p in roster}
        room["avatars"] = {k: v for k, v in room["avatars"].items() if k in ids}
        room["positions"] = {p["id"]: room["positions"].get(p["id"], spawn(i)) for i, p in enumerate(roster)}
        for pid, ws in list(self.walk_sessions.get(room["id"], {}).items()):
            if pid not in ids:
                await ws.close(code=1001)
        if room["phase"] != "LOBBY":
            for position in room["positions"].values():
                position["moving"] = False
        if changed:
            await self.broadcast_walk(room)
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
        for ws in list(self.walk_sessions.pop(room["id"], {}).values()):
            await ws.close(code=1001)
        self.walk_clocks = {key: value for key, value in self.walk_clocks.items() if key[0] != room["id"]}
        return web.json_response({"ok": True})

    def walk_state(self, room):
        now = time.monotonic()
        # 沒有收到後續步伐時保留最後座標，但讓遠端畫面停止播放走路動畫。
        positions = {pid: {**point, "moving": bool(point["moving"] and now - self.walk_clocks.get((room["id"], pid), 0) < .6)}
                     for pid, point in room["positions"].items()}
        return {"type": "state", "phase": room["phase"], "game_id": room["game_id"], "positions": positions}

    async def broadcast_walk(self, room):
        async def deliver(ws):
            try:
                await asyncio.wait_for(ws.send_json(self.walk_state(room)), .5)
            except (ConnectionError, asyncio.TimeoutError, RuntimeError):
                await ws.close()
        await asyncio.gather(*(deliver(ws) for ws in list(self.walk_sessions.get(room["id"], {}).values()) if not ws.closed))

    async def walk(self, request):
        """Untrusted cosmetic presence, isolated from the BC game connection."""
        self.prune()
        rid = request.match_info["rid"]
        room = self.rooms.get(rid)
        if not room:
            raise web.HTTPNotFound()
        ws = web.WebSocketResponse(max_msg_size=1024, heartbeat=15)
        await ws.prepare(request)
        pid = None
        try:
            claim = await ws.receive_json(timeout=5)
            if not isinstance(claim, dict):
                return ws
            candidate = claim.get("player_id")
            if not isinstance(candidate, str):
                return ws
            pid = candidate
            if not any(p["id"] == pid and p["name"] == claim.get("name") for p in room["roster"]):
                return ws
            sessions = self.walk_sessions.setdefault(rid, {})
            previous = sessions.get(pid)
            if previous and not previous.closed:
                await ws.close(code=1008, message=b"Player already present")
                return ws
            sessions[pid] = ws
            self.walk_clocks[(rid, pid)] = time.monotonic()
            await ws.send_json(self.walk_state(room))
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = msg.json()
                except (ValueError, TypeError):
                    continue
                if rid not in self.rooms or pid not in room["positions"]:
                    break
                if room["phase"] != "LOBBY":
                    await ws.send_json(self.walk_state(room))
                    continue
                # 以伺服器經過時間和上一個已接受的座標判斷這一步是否合理。
                now = time.monotonic()
                elapsed = now - self.walk_clocks[(rid, pid)]
                if elapsed < .06:
                    continue
                point = valid_move(data, room["positions"][pid], elapsed)
                if point:
                    room["positions"][pid] = point
                    self.walk_clocks[(rid, pid)] = now
                    await self.broadcast_walk(room)
                else:
                    await ws.send_json(self.walk_state(room))
        except (ValueError, TypeError, asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            if self.walk_sessions.get(rid, {}).get(pid) is ws:
                del self.walk_sessions[rid][pid]
                self.walk_clocks.pop((rid, pid), None)
                if pid in room["positions"]:
                    room["positions"][pid]["moving"] = False
                    if rid in self.rooms:
                        await self.broadcast_walk(room)
            await ws.close()
        return ws

    async def cleanup(self, app):
        for sessions in list(self.walk_sessions.values()):
            for ws in list(sessions.values()):
                await ws.close(code=1001)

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
        app.on_shutdown.append(self.cleanup)
        async def health(request):
            return web.json_response({"ok": True, "service": "bc-directory"})
        app.add_routes([
            web.get("/health", health),
            web.get("/rooms", self.listing), web.post("/rooms", self.create),
            web.get("/rooms/{rid}", self.detail), web.patch("/rooms/{rid}", self.update),
            web.delete("/rooms/{rid}", self.remove), web.post("/rooms/{rid}/avatar", self.avatar),
            web.get("/rooms/{rid}/walk", self.walk),
        ])
        return app


def run(args):
    print(f"Room directory: http://{args.host}:{args.port}", flush=True)
    web.run_app(Directory().app(), host=args.host, port=args.port, print=None)
