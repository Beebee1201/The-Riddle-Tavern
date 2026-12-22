"""Local HTTP UI + native TCP client. One browser tab is one player connection."""
from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web
import bc
from .avatars import DEFAULT, OPTIONS, normalize
from .directory import Directory
from .interactions import COOLDOWN, message as interaction_message

ROOT = Path(__file__).resolve().parent.parent


# 一個瀏覽器分頁透過 Peer 接收介面操作。BrowserClient 是真正加入 BC 伺服器的玩家，
# 把按鈕操作轉成遊戲訊息，也沿用 Client 的承諾、揭示和候選更新。
class BrowserClient(bc.Client):
    def __init__(self, peer, host, port, name, team, display_host=None):
        super().__init__(SimpleNamespace(host=host, port=port, name=name, team=team))
        self.peer = peer
        self.prompt = None
        self.deadline = 0
        self.connected = False
        self.game_id = None
        self.phase = "CONNECTING"
        self.last_turn = 0
        self.last_interaction = -float("inf")
        self.display_host = display_host or host

    def emit(self, event, **data):
        self.peer.emit(event, **data)

    def show(self, text):
        # Structured messages drive the UI; don't expose secret-bearing console text.
        pass

    def log_warning(self, exc):
        self.emit("notice", level="error", text=f"無法儲存玩家日誌：{exc}")

    async def run(self):
        try:
            self.reader, self.writer = await asyncio.wait_for(
                asyncio.open_connection(self.a.host, self.a.port, limit=bc.MAX_LINE), 8)
            self.connected = True
            folder = self.peer.hub.client_log_dir
            # Public sessions deliberately do not persist player-side secrets.
            # Keep None distinct from a default directory when sharing Client IO.
            if folder is not None:
                self.open_log(folder)
            self.emit("connection", connected=True, host=self.display_host, port=self.a.port)
            await self.send({"type": "HELLO", "protocol": bc.PROTOCOL, "name": self.a.name,
                             "team": self.a.team, "kind": "human", "software": "BC-Club/1.0"})
            await self.receive_messages()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.emit("notice", level="error", text=f"連線失敗：{exc}")
        finally:
            self.connected = False
            self.clear_prompt()
            self.close_log()
            if self.task:
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)
            if hasattr(self, "writer"):
                self.writer.close()
                with contextlib.suppress(Exception):
                    await self.writer.wait_closed()
            self.emit("connection", connected=False, finished=self.finished)

    def clear_prompt(self):
        self.prompt = None
        self.emit("prompt", prompt=None)

    def set_prompt(self, kind, timeout, **extra):
        # Python 用單調時鐘判定逾時，瀏覽器用 expires 換算畫面的倒數。
        self.deadline = time.monotonic() + timeout
        self.prompt = {"kind": kind, "expires": time.time() + timeout, **extra}
        self.emit("prompt", prompt=self.prompt)

    async def do_commit(self):
        self.set_prompt("commit", self.rules["commit_timeout"])

    async def do_guess(self, turn_id):
        self.set_prompt("guess", self.rules["guess_timeout"], turn_id=turn_id)

    async def do_feedback(self, turn_id, guesser, guess):
        a, b = bc.score(guess, self.secret)
        self.set_prompt("feedback", self.rules["feedback_timeout"], turn_id=turn_id,
                        guess=guess, a=a, b=b)

    async def handle(self, m):
        t = m["type"]
        # A late lobby update is legal but must not reset a live game or form.
        if t == "LOBBY" and self.phase not in ("CONNECTING", "LOBBY"):
            return
        if t == "WELCOME" and not bc.VERSION_RE.fullmatch(str(m.get("protocol", ""))):
            raise ValueError("伺服器協定版本不支援")
        # 先收掉上一個表單。共用客戶端若判定輪到自己，才會呼叫對應方法開新表單。
        if t in ("COMMITS", "TURN", "GUESS_MADE", "TURN_RESULT", "REVEAL_REQUEST", "GAME_OVER"):
            self.clear_prompt()
        if t == "GAME_START":
            self.phase, self.game_id = "COMMIT", m["game_id"]
        elif t == "WELCOME":
            self.phase = "LOBBY"
        elif t == "TURN":
            self.phase, self.last_turn = "PLAY", m["turn_id"]
        elif t == "GAME_OVER":
            self.phase = "OVER"
        if t == "REVEALED":
            verdict, bad = bc.verify_reveal(self.commits.get(m.get("player")),
                self.records.get(m.get("player"), []), m.get("secret"), m.get("salt"))
            if verdict != m.get("verdict"):
                self.emit("notice", level="error", text="揭示結果與本機驗證不一致")
        await super().handle(m)
        self.emit("protocol", message=m)
        if t == "ERROR":
            if m.get("fatal"):
                self.finished = True
            elif self.prompt and self.prompt.get("submitted") and m.get("code") in ("BAD_FIELD", "INVALID_VALUE"):
                self.prompt.pop("submitted", None)
                self.emit("prompt", prompt=self.prompt)
        if t == "WELCOME":
            self.peer.avatar_uploaded = False

    async def action(self, d):
        kind = d.get("kind")
        if kind == "interaction":
            if not self.me or self.me not in self.players:
                raise ValueError("請等候入座後再互動")
            text = interaction_message(d.get("action"), d.get("target"), self.players, self.me)
            if time.monotonic() - self.last_interaction < COOLDOWN:
                raise ValueError("稍等一下，再做下一個動作")
            # Only a normal, readable CHAT travels over BC/1.0. No custom fields.
            await self.send({"type": "CHAT", "text": text})
            self.last_interaction = time.monotonic()
            return
        if kind == "chat":
            text = d.get("text")
            if not bc.valid_text(text, 1, 200):
                raise ValueError("聊天限 1–200 字，不能含控制字元")
            await self.send({"type": "CHAT", "text": text})
            return
        prompt = self.prompt
        # 表單可能在點擊後到送達前逾時或被替換，橋接層依當下狀態再驗證一次。
        if not prompt or prompt["kind"] != kind or time.monotonic() >= self.deadline:
            raise ValueError("目前不需要這項操作，或已超過時限")
        if prompt.get("submitted"):
            raise ValueError("已送出，請等待伺服器")
        if kind in ("commit", "guess"):
            value = d.get("value")
            if not bc.valid_number(value):
                raise ValueError("請輸入四個不重複的半形數字，可從 0 開始")
            if kind == "commit":
                await self.commit_secret(value)
                self.emit("secret", secret=value)
            else:
                await self.send({"type": "GUESS", "turn_id": prompt["turn_id"], "guess": value})
        elif kind == "feedback":
            a, b = d.get("a"), d.get("b")
            if not bc.is_int(a) or not bc.is_int(b) or (a, b) not in bc.VALID_FEEDBACK:
                raise ValueError("這不是合法的 A／B 組合")
            if (a, b) != (prompt["a"], prompt["b"]) and d.get("confirmed") is not True:
                raise ValueError("修改回報後需要再次確認")
            await self.send({"type": "FEEDBACK", "turn_id": prompt["turn_id"], "a": a, "b": b})
        else:
            raise ValueError("不支援的操作")
        prompt["submitted"] = True
        # 送出時會等待網路，期間可能已收到下一階段。只有目前的表單才能回傳給畫面。
        if self.prompt is prompt:
            self.emit("prompt", prompt=prompt)


class HostedServer(bc.Server):
    def __init__(self, hub, args):
        super().__init__(args)
        self.hub = hub

    def start_console(self):
        pass

    def say(self, text):
        print(f"[room] {text}", flush=True)

    def broadcast(self, msg):
        # 先走標準廣播，再通知 Hub 同步網頁房主面板和房間目錄。
        super().broadcast(msg)
        self.hub.host_changed.set()


class Peer:
    def __init__(self, hub, ws):
        self.hub, self.ws = hub, ws
        self.client = None
        self.client_task = None
        self.profile = {"name": "", "team": "G00", "avatar": dict(DEFAULT)}
        self.room_id = None
        self.avatar_uploaded = False
        self.outbox = asyncio.Queue(maxsize=300)
        self.walk_task = self.walk_socket = None
        self.walk_retry_after = 0
        self.sender = asyncio.create_task(self.send_loop())
        self.close_lock = asyncio.Lock()
        self.closed = False
        self.slow_close = False

    def emit(self, event, **data):
        if self.ws.closed:
            return
        # BC 收訊端只將事件排隊。瀏覽器太慢時關閉該分頁連線，避免一直堆積。
        try:
            self.outbox.put_nowait({"event": event, **data})
        except asyncio.QueueFull:
            if not self.slow_close:
                self.slow_close = True
                asyncio.create_task(self.ws.close(code=1013, message=b"Slow browser"))

    async def send_loop(self):
        try:
            while True:
                await asyncio.wait_for(self.ws.send_json(await self.outbox.get()), 5)
        except (asyncio.TimeoutError, ConnectionError, RuntimeError):
            await self.ws.close(code=1013, message=b"Slow browser")

    async def disconnect(self):
        if self.walk_task:
            self.walk_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.walk_task
        self.walk_task = self.walk_socket = None
        self.walk_retry_after = 0
        if self.client_task:
            self.client_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.client_task
        self.client = self.client_task = None
        self.room_id = None
        self.emit("walk", online=False, positions={})

    async def watch_walk(self, client, rid, directory):
        # 走動狀態從目錄的 WebSocket 取得。BC 連線由 BrowserClient 單獨維護。
        try:
            async with self.hub.http.ws_connect(directory + f"/rooms/{rid}/walk", heartbeat=15,
                                                max_msg_size=32768) as socket:
                self.walk_socket = socket
                await socket.send_json({"player_id": client.me, "name": client.a.name})
                async for msg in socket:
                    if msg.type != WSMsgType.TEXT or self.client is not client or self.room_id != rid:
                        break
                    data = msg.json()
                    if not isinstance(data, dict) or data.get("type") != "state":
                        continue
                    if client.game_id and client.game_id != data.get("game_id"):
                        continue
                    positions = data.get("positions")
                    if isinstance(positions, dict):
                        self.emit("walk", online=True, positions=positions)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass  # Optional animation transport must never stop a BC match.
        finally:
            self.walk_socket = None
            self.walk_retry_after = time.monotonic() + 3
            if self.client is client:
                self.emit("walk", online=False)

    async def command(self, d):
        op = d.get("op")
        if op == "profile":
            if not bc.valid_text(d.get("name"), 1, 20) or not bc.valid_text(d.get("team"), 1, 20):
                raise ValueError("玩家名稱與組別各需 1–20 字，不能含控制字元")
            if self.client and self.client.connected and (d["name"] != self.profile["name"] or d["team"] != self.profile["team"]):
                raise ValueError("請離開房間後再修改名字或組別")
            self.profile = {"name": d["name"], "team": d["team"], "avatar": normalize(d.get("avatar"))}
            self.avatar_uploaded = False
            self.emit("profile", profile=self.profile)
        elif op == "join":
            if not self.profile["name"]:
                raise ValueError("請先設定玩家名稱")
            host, port, rid = d.get("host"), d.get("port"), d.get("room_id")
            if not isinstance(host, str) or not 1 <= len(host) <= 253 or type(port) is not int or not 1 <= port <= 65535:
                raise ValueError("請填入有效主機位址與埠號")
            # 每個分頁只有一個 BC 玩家連線。換桌時，舊連線和走動訂閱一併清理。
            await self.disconnect()
            connect_host, self.room_id = await self.hub.resolve_target(self, host, port, rid)
            self.avatar_uploaded = False
            self.client = BrowserClient(self, connect_host, port, self.profile["name"], self.profile["team"], display_host=host)
            self.client_task = asyncio.create_task(self.client.run())
        elif op == "leave":
            await self.disconnect()
            self.emit("left")
        elif op == "action":
            if not self.client or not self.client.connected:
                raise ValueError("尚未連上遊戲伺服器")
            await self.client.action(d)
        elif op == "move":
            if not self.client or not self.client.connected or self.client.phase != "LOBBY":
                return  # A final in-flight step may arrive as the game starts.
            if self.walk_socket and not self.walk_socket.closed:
                await self.walk_socket.send_json({k: d.get(k) for k in ("x", "y", "direction", "moving")})
        elif op == "create":
            await self.hub.create_room(d, self)
        elif op in ("start", "close_room"):
            await self.hub.control_room(self, op)
        elif op == "directory":
            if getattr(self.hub, "public", False):
                raise ValueError("網站已使用共用目錄，不需要另外設定")
            url = str(d.get("url", "")).rstrip("/")
            if urlparse(url).scheme not in ("http", "https") or not urlparse(url).hostname:
                raise ValueError("目錄位址需要 http:// 或 https://")
            if self.hub.hosted or any(p.client and p.client.connected for p in self.hub.peers):
                raise ValueError("請先關閉並離開房間，再切換目錄")
            self.hub.directory_url = url
            self.hub.directory_online = None
            self.hub.broadcast("directory", url=url, online=None)
        else:
            raise ValueError("未知操作")

    async def close(self):
        async with self.close_lock:
            if self.closed:
                return
            self.closed = True
            await self.disconnect()
            await self.hub.close_owned_room(self)
            self.sender.cancel()
            with contextlib.suppress(asyncio.CancelledError, ConnectionError):
                await self.sender


class Hub:
    def __init__(self, args):
        self.args = args
        self.peers = set()
        self.directory_url = args.directory.rstrip("/") if args.directory else ""
        self.directory_online = None
        self.cookie = secrets.token_urlsafe(32)
        self.hosted = self.host_task = self.host_socket = self.owner = None
        self.room = None
        self.room_token = None
        self.host_changed = asyncio.Event()
        self.closing = False
        self.log_dir = Path(getattr(args, "log_dir", ROOT / "logs"))
        self.client_log_dir = getattr(args, "client_log_dir", ROOT / "client-logs")
        if self.client_log_dir is not None:
            self.client_log_dir = Path(self.client_log_dir)

    async def resolve_target(self, peer, host, port, rid):
        # 從房間列表加入時，重新核對目錄中的位址。直接連線也可在符合本機房間時對應到目錄。
        if rid:
            room = (await self.directory_call("GET", f"/rooms/{rid}"))["room"]
            if room["host"] != host or room["port"] != port:
                raise ValueError("房間位址已變更，請重新整理列表")
        elif self.hosted and self.room and port == self.room["port"] and host in (
                "127.0.0.1", "localhost", self.room["host"]):
            rid = self.room.get("id")
        target = "127.0.0.1" if self.owner is peer and self.hosted and port == self.hosted.a.port else host
        return target, rid

    async def control_room(self, peer, op):
        if self.owner is not peer:
            raise ValueError("只有開房者能操作")
        if op == "close_room":
            await self.close_room()
            peer.emit("left")
            return
        server = self.hosted
        if not server or server.phase != "LOBBY" or len(server.players) < 2:
            raise ValueError("至少兩位玩家加入後才能提早開始")
        server.manual_start = True
        server.changed.set()

    async def close_owned_room(self, peer):
        if self.owner is peer:
            await self.close_room()

    def broadcast(self, event, **data):
        for peer in list(self.peers):
            peer.emit(event, **data)

    async def directory_call(self, method, path, data=None, owner=False):
        if not self.directory_url:
            raise ValueError("尚未設定房間目錄")
        headers = {"Authorization": f"Bearer {self.room_token}"} if owner else {}
        async with self.http.request(method, self.directory_url + path, json=data, headers=headers) as r:
            if r.status >= 400:
                raise ValueError((await r.text())[:180])
            return await r.json()

    def host_state(self):
        if not self.hosted:
            return None
        s = self.hosted
        return {"phase": s.phase, "roster": [p.public() for p in s.players.values() if p.status != "REMOVED"],
                "game_id": s.game_id, "port": s.a.port, "title": self.room["title"],
                "host": self.room["host"], "id": self.room.get("id"), "capacity": s.a.players}

    async def create_room(self, d, owner):
        if self.hosted:
            raise ValueError("本機已經有一個房間，請先關閉")
        if not owner.profile["name"]:
            raise ValueError("請先設定玩家名稱")
        players, bots, port = d.get("players"), d.get("bots"), d.get("port")
        title, public_host = d.get("title"), d.get("public_host")
        if (type(players) is not int or not 2 <= players <= 6
                or type(bots) is not int or not 0 <= bots < players
                or type(port) is not int or not 1 <= port <= 65535
                or not bc.valid_text(title, 1, 40)
                or not isinstance(public_host, str) or not 1 <= len(public_host) <= 253):
            raise ValueError("房間設定不合法；AI 數量必須小於總人數")
        args = SimpleNamespace(host="0.0.0.0", port=port, players=players, bots=bots,
            bot_cmd=None, guess_timeout=60.0, feedback_timeout=60.0, commit_timeout=30.0,
            reveal_timeout=15.0, max_turns=120, max_skips=3, games=1, log_dir=str(self.log_dir),
            bot_client_log_dir=self.client_log_dir)
        server = HostedServer(self, args)
        # Bind before registration: a busy port must never create a phantom room.
        try:
            sock = await asyncio.start_server(server.handle_conn, args.host, port, limit=bc.MAX_LINE, reuse_address=True)
        except OSError as exc:
            raise ValueError(f"遊戲埠號 {port} 無法使用，可能已被占用或由系統保留。請換一個埠號，例如 15041。") from exc
        self.hosted, self.host_socket, self.owner = server, sock, owner
        self.room = {"title": title, "host": public_host, "port": port, "capacity": players}
        try:
            result = await self.directory_call("POST", "/rooms", self.room)
            self.room, self.room_token = result["room"], result["token"]
        except Exception:
            owner.emit("notice", level="info", text="房間已開啟；目錄連不上，可用 IP 與埠號直接加入")
        self.host_task = asyncio.create_task(self.run_host(server, sock))
        self.broadcast_host()
        owner.emit("created", room=self.room, connect_host="127.0.0.1")

    def broadcast_host(self):
        state = self.host_state()
        for p in self.peers:
            p.emit("host", room=state, owner=p is self.owner)

    async def run_host(self, server, sock):
        try:
            await server.run_game()
            await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.broadcast("notice", level="error", text=f"房間錯誤：{exc}")
        finally:
            # 停止接受新玩家。等既有連線結束的工作交給 close_room。
            sock.close()
            self.host_changed.set()

    async def close_room(self):
        if self.closing or not self.hosted:
            return
        self.closing = True
        server = self.hosted
        try:
            # 先停止監聽和本局，再關閉玩家連線。Python 3.12 的 wait_closed 會等既有連線結束。
            if self.host_socket:
                self.host_socket.close()
            if self.host_task:
                self.host_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self.host_task
            for conn in list(server.conns):
                conn.close()
            if self.host_socket:
                await self.host_socket.wait_closed()
            await server.reap_bots()
            if server.logf:
                server.logf.close()
                server.logf = None
            if self.room and self.room.get("id"):
                with contextlib.suppress(Exception):
                    await self.directory_call("DELETE", f"/rooms/{self.room['id']}", owner=True)
        finally:
            self.hosted = self.host_socket = self.host_task = self.owner = None
            self.room = self.room_token = None
            self.closing = False
            self.broadcast_host()

    async def maintenance(self):
        tick = 0
        while True:
            try:
                if self.hosted and self.room and self.room.get("id"):
                    state = self.host_state()
                    await self.directory_call("PATCH", f"/rooms/{self.room['id']}", state, owner=True)
                if self.hosted:
                    self.broadcast_host()
                if tick % 3 == 0:
                    try:
                        rooms = await self.directory_call("GET", "/rooms")
                        self.directory_online = True
                        self.broadcast("rooms", **rooms)
                    except Exception:
                        self.directory_online = False
                    self.broadcast("directory", url=self.directory_url, online=self.directory_online)
                # 同輪同步中，同房間的瀏覽器共用一次目錄查詢。
                room_cache = {}
                for peer in list(self.peers):
                    c = peer.client
                    if not c or not c.connected or not c.me or not peer.room_id:
                        continue
                    rid = peer.room_id
                    if not peer.avatar_uploaded:
                        try:
                            await self.directory_call("POST", f"/rooms/{rid}/avatar", {
                                "player_id": c.me, "name": c.a.name, "avatar": peer.profile["avatar"]})
                            peer.avatar_uploaded = True
                        except Exception:
                            continue
                    if rid not in room_cache:
                        try:
                            room_cache[rid] = (await self.directory_call("GET", f"/rooms/{rid}"))["room"]
                        except Exception:
                            room_cache[rid] = None
                    room = room_cache[rid]
                    if room and (not c.game_id or c.game_id == room["game_id"]):
                        peer.emit("avatars", avatars=room["avatars"])
                        if ("positions" in room and (not peer.walk_task or peer.walk_task.done())
                                and time.monotonic() >= peer.walk_retry_after):
                            peer.walk_task = asyncio.create_task(peer.watch_walk(c, rid, self.directory_url))
                if self.host_task and self.host_task.done():
                    await self.close_room()
            except asyncio.CancelledError:
                raise
            except Exception:
                pass  # A directory outage must never interrupt a match.
            tick += 1
            self.host_changed.clear()
            try:
                await asyncio.wait_for(self.host_changed.wait(), 1)
            except asyncio.TimeoutError:
                pass

    async def websocket(self, request):
        ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20)
        await ws.prepare(request)
        peer = Peer(self, ws)
        self.peers.add(peer)
        peer.emit("hello", avatar=DEFAULT, options=OPTIONS, directory=self.directory_url)
        self.broadcast_host()
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        d = json.loads(msg.data)
                        if not isinstance(d, dict):
                            raise ValueError("操作格式錯誤")
                        await peer.command(d)
                    except Exception as exc:
                        peer.emit("notice", level="error", text=str(exc))
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.peers.discard(peer)
            await peer.close()
        return ws

    async def lifecycle(self, app):
        self.http = ClientSession(timeout=ClientTimeout(total=4))
        directory_runner = None
        if not self.directory_url:
            # 沒指定共用目錄時，本機 UI 用獨立的 loopback 埠啟動一份目錄。
            directory_runner = web.AppRunner(Directory().app())
            await directory_runner.setup()
            site = web.TCPSite(directory_runner, "127.0.0.1", 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            self.directory_url = f"http://127.0.0.1:{port}"
        task = asyncio.create_task(self.maintenance())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        for p in list(self.peers):
            await p.ws.close(code=1001)
        await self.close_room()
        await self.http.close()
        if directory_runner:
            await directory_runner.cleanup()

    def app(self):
        @web.middleware
        async def protect(request, handler):
            # Only this loopback UI's pages may control native sockets/processes.
            host = request.host.split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                raise web.HTTPForbidden(text="Local UI only")
            origin = request.headers.get("Origin")
            if origin and origin != f"http://{request.host}":
                raise web.HTTPForbidden(text="Origin rejected")
            if request.path == "/ws" and request.cookies.get("bc_ui") != self.cookie:
                raise web.HTTPForbidden(text="Open the local UI first")
            response = await handler(request)
            if request.path == "/":
                response.set_cookie("bc_ui", self.cookie, httponly=True, samesite="Strict")
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response

        app = web.Application(middlewares=[protect], client_max_size=16384)
        app.cleanup_ctx.append(self.lifecycle)
        async def index(request):
            return web.FileResponse(ROOT / "web" / "index.html")

        async def health(request):
            return web.json_response({"ok": True})

        async def credits(request):
            return web.FileResponse(ROOT / "web" / "credits.html")

        async def credit_table(request):
            return web.FileResponse(ROOT / "assets" / "LPC-CREDITS.csv")

        app.add_routes([
            web.get("/", index),
            web.get("/health", health),
            web.get("/ws", self.websocket),
            web.get("/credits", credits),
            web.get("/credits.csv", credit_table),
            web.static("/static", ROOT / "web", show_index=False),
        ])
        return app


def run(args):
    import webbrowser
    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser:
        async def launch(app):
            asyncio.get_running_loop().call_later(0.7, webbrowser.open, url)
        hub = Hub(args)
        app = hub.app()
        app.on_startup.append(launch)
    else:
        app = Hub(args).app()
    print(f"BC CLUB: {url}", flush=True)
    web.run_app(app, host="127.0.0.1", port=args.port, print=None)
