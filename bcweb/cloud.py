"""Bounded public website bridge. The local UI remains a separate mode.

Only configured local BC rooms are dialable. Public visitors cannot change the
directory, select bind addresses/ports, or use this server as an arbitrary TCP
proxy. Nginx is the sole external HTTP entry point.
"""
from __future__ import annotations

import asyncio
from collections import Counter, deque
import contextlib
import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

from .app import Hub, Peer, ROOT
from .directory import Directory
from .avatars import DEFAULT, OPTIONS


class CloudRoom(Hub):
    def __init__(self, root, port):
        super().__init__(root.args)
        self.root = root
        self.port = port
        self.http = root.http
        self.directory_url = root.directory_url
        self.created_at = time.monotonic()
        # 每桌管理自己的 BC 伺服器，瀏覽器的 WebSocket 集合則由公開網站集中管理。
        self.peers = root.peers

    def broadcast_host(self):
        self.root.broadcast_host()

    def broadcast(self, event, **data):
        for peer in list(self.root.peers):
            if peer is self.owner or (self.room and peer.room_id == self.room.get("id")):
                peer.emit(event, **data)

    async def close_room(self):
        try:
            await super().close_room()
        finally:
            self.root.rooms.pop(self.port, None)
            self.root.broadcast_host()


class CloudHub(Hub):
    public = True
    MAX_PEERS = 48
    MAX_PER_IP = 24

    def __init__(self, args):
        args.directory = ""
        args.client_log_dir = None  # Don't persist visitors' unrevealed secrets.
        super().__init__(args)
        parsed = urlsplit(args.public_origin)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ("", "/")
                or (parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"))):
            raise ValueError("公開網站須使用明確的 HTTPS Origin")
        if not re.fullmatch(r"[a-zA-Z0-9.-]{1,253}", args.public_host):
            raise ValueError("公開主機名稱不合法")
        if not 1 <= args.room_count <= 4:
            raise ValueError("公開模式最多四個房間")
        self.origin = args.public_origin.rstrip("/")
        self.authority = parsed.netloc
        self.public_host = args.public_host
        self.ports = tuple(range(args.room_port_start, args.room_port_start + args.room_count))
        if (min(self.ports) < 1024 or max(self.ports) > 65535
                or set(self.ports) & {5040, args.port, args.directory_port}):
            raise ValueError("房間埠號範圍不合法")
        self.rooms = {}
        self.room_lock = asyncio.Lock()
        self.creation_history = {}
        self.cookie_key = secrets.token_bytes(32)
        self.pending = Counter()

    def token(self):
        body = f"{int(time.time())}.{secrets.token_urlsafe(24)}"
        return body + "." + hmac.new(self.cookie_key, body.encode(), hashlib.sha256).hexdigest()

    def valid_token(self, token):
        if not isinstance(token, str) or len(token) > 160:
            return False
        try:
            stamp, nonce, signature = token.split(".")
            if not 0 <= time.time() - int(stamp) <= 86400 or len(nonce) != 32:
                return False
            expected = hmac.new(self.cookie_key, f"{stamp}.{nonce}".encode(), hashlib.sha256).hexdigest()
            return hmac.compare_digest(signature, expected)
        except (ValueError, OverflowError):
            return False

    def broadcast(self, event, **data):
        if event == "directory":
            data["url"] = ""  # Internal service address is not browser configuration.
        super().broadcast(event, **data)

    def owned_room(self, peer):
        return next((room for room in self.rooms.values() if room.owner is peer), None)

    def broadcast_host(self):
        for peer in list(self.peers):
            room = self.owned_room(peer)
            peer.emit("host", room=room.host_state() if room else None, owner=bool(room))

    async def resolve_target(self, peer, host, port, rid):
        # 瀏覽器使用對外公布的位址找房。Python 在同一台主機上連入對應的 BC 埠。
        if host != self.public_host:
            raise ValueError("公開網站只能連入本站房間；他組伺服器請使用本機客戶端")
        if port == 5040 and not rid:
            return "127.0.0.1", None
        room = self.rooms.get(port)
        if not room or not room.room or (rid and room.room.get("id") != rid):
            raise ValueError("房間已關閉，請重新整理列表")
        return "127.0.0.1", room.room.get("id")

    async def create_room(self, data, owner):
        # 檢查容量、保留埠號和建立房間要放在同一把鎖內，避免同時開房選到同一個埠。
        async with self.room_lock:
            if self.owned_room(owner):
                raise ValueError("你已經主持一個房間，請先關閉")
            if len(self.rooms) >= len(self.ports):
                raise ValueError("酒館目前客滿，請先加入現有房間，或稍後再開桌")
            if type(data.get("bots")) is not int or not 0 <= data["bots"] <= 3:
                raise ValueError("公開房間最多加入三位 AI")
            now = time.monotonic()
            history = self.creation_history.setdefault(owner.remote_ip, deque())
            while history and now - history[0] >= 60:
                history.popleft()
            if len(history) >= 3:
                raise ValueError("開房太頻繁，請稍候一分鐘")
            history.append(now)
            for port in self.ports:
                if port in self.rooms:
                    continue
                room = CloudRoom(self, port)
                self.rooms[port] = room
                try:
                    await room.create_room({**data, "port": port, "public_host": self.public_host}, owner)
                    if not room.room or not room.room.get("id"):
                        raise ValueError("房間目錄暫時無法使用，請稍後再試")
                    return
                except BaseException:
                    await room.close_room()
                    raise
            raise ValueError("暫時沒有可用房間")

    async def control_room(self, peer, op):
        room = self.owned_room(peer)
        if not room:
            raise ValueError("只有開房者能操作")
        await room.control_room(peer, op)

    async def close_owned_room(self, peer):
        room = self.owned_room(peer)
        if room:
            await room.close_room()

    async def maintain_rooms(self):
        while True:
            for room in list(self.rooms.values()):
                if room.closing:
                    continue
                age = time.monotonic() - room.created_at
                try:
                    # 等候中的房間有較短上限。已開局的房間另外受整桌使用時間限制。
                    expired = age > 7200 or (age > 600 and room.hosted and room.hosted.phase == "LOBBY")
                    if expired:
                        room.broadcast("notice", level="info", text="這桌已超過等候或使用時間，請重新開房")
                    if expired or (room.host_task and room.host_task.done()):
                        await room.close_room()
                    elif room.hosted and room.room:
                        await room.directory_call("PATCH", f"/rooms/{room.room['id']}", room.host_state(), owner=True)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Optional cosmetic maintenance never interrupts active TCP.
                    continue
            self.broadcast_host()
            now = time.monotonic()
            self.creation_history = {ip: history for ip, history in self.creation_history.items()
                                     if history and now - history[-1] < 120}
            await asyncio.sleep(.5)

    async def websocket(self, request):
        remote_ip = request.headers.get("X-Real-IP", request.remote or "unknown")
        if (len(self.peers) + sum(self.pending.values()) >= self.MAX_PEERS
                or Counter(getattr(p, "remote_ip", None) for p in self.peers)[remote_ip] + self.pending[remote_ip] >= self.MAX_PER_IP):
            raise web.HTTPTooManyRequests(text="酒館目前人數較多，請稍後再試")
        ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20, receive_timeout=90)
        # Reserve capacity before awaiting prepare, without starting a sender
        # that could write to a WebSocket whose handshake isn't complete yet.
        self.pending[remote_ip] += 1
        try:
            await ws.prepare(request)
        finally:
            self.pending[remote_ip] -= 1
            if not self.pending[remote_ip]:
                del self.pending[remote_ip]
        peer = Peer(self, ws)
        peer.remote_ip = remote_ip
        self.peers.add(peer)
        try:
            peer.emit("hello", avatar=DEFAULT, options=OPTIONS,
                      directory="", cloud=True, public_host=self.public_host,
                      limits={"rooms": len(self.ports), "bots": 3, "wait_minutes": 10})
            self.broadcast_host()
            tokens, last = 80.0, time.monotonic()
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                # 短時間可以連續操作。持續送太快會用完額度，額度依經過時間補回。
                now = time.monotonic()
                tokens = min(80, tokens + (now - last) * 40)
                last = now
                if tokens < 1:
                    await ws.close(code=1008, message=b"Message rate exceeded")
                    break
                tokens -= 1
                try:
                    data = message.json()
                    if not isinstance(data, dict):
                        raise ValueError("操作格式錯誤")
                    await asyncio.wait_for(peer.command(data), 20)
                except (ValueError, TypeError, KeyError, asyncio.TimeoutError) as exc:
                    peer.emit("notice", level="error", text=str(exc) or "操作逾時，請稍後再試")
        finally:
            self.peers.discard(peer)
            await peer.close()
        return ws

    async def lifecycle(self, app):
        self.http = ClientSession(timeout=ClientTimeout(total=4), trust_env=False)
        runner = web.AppRunner(Directory().app())
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", self.args.directory_port)
        await site.start()
        self.directory_url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        tasks = [asyncio.create_task(self.maintenance()), asyncio.create_task(self.maintain_rooms())]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            for peer in list(self.peers):
                await peer.ws.close(code=1001)
            for room in list(self.rooms.values()):
                await room.close_room()
            await self.http.close()
            await runner.cleanup()

    def app(self):
        @web.middleware
        async def protect(request, handler):
            if request.host != self.authority:
                raise web.HTTPForbidden(text="Host rejected")
            origin = request.headers.get("Origin")
            if origin and origin != self.origin:
                raise web.HTTPForbidden(text="Origin rejected")
            if request.path == "/ws" and (origin != self.origin or not self.valid_token(request.cookies.get("bc_web"))):
                raise web.HTTPForbidden(text="Open this website first")
            response = await handler(request)
            if request.path == "/" and not self.valid_token(request.cookies.get("bc_web")):
                response.set_cookie("bc_web", self.token(), max_age=86400, httponly=True,
                                    secure=self.origin.startswith("https:"), samesite="Strict", path="/")
            if request.path == "/":
                response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            return response

        app = web.Application(middlewares=[protect], client_max_size=16384)
        app.cleanup_ctx.append(self.lifecycle)

        async def index(request):
            return web.FileResponse(ROOT / "web/index.html")

        async def health(request):
            return web.json_response({"ok": True, "service": "riddle-tavern-web"})

        async def credits(request):
            return web.FileResponse(ROOT / "web/credits.html")

        async def credit_table(request):
            return web.FileResponse(ROOT / "assets/LPC-CREDITS.csv")

        app.add_routes([web.get("/", index), web.get("/health", health),
                        web.get("/ws", self.websocket), web.get("/credits", credits),
                        web.get("/credits.csv", credit_table),
                        web.static("/static", ROOT / "web", show_index=False)])
        return app


def run(args):
    hub = CloudHub(args)
    print(f"The Riddle Tavern: {hub.origin} (upstream 127.0.0.1:{args.port})", flush=True)
    web.run_app(hub.app(), host="127.0.0.1", port=args.port, print=None)
