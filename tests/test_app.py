"""Integration checks for the added UI bridge and separate cosmetic directory."""
import asyncio
import socket
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import ClientSession, CookieJar, WSServerHandshakeError
from aiohttp.test_utils import TestServer

import bc
from bcweb.app import Hub
from bcweb.avatars import DEFAULT, normalize
from bcweb.directory import Directory


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def until(ws, predicate, timeout=15):
    async def receive():
        while True:
            d = await ws.receive_json()
            if d.get("event") == "notice" and d.get("level") == "error":
                raise AssertionError(d["text"])
            if predicate(d):
                return d
    return await asyncio.wait_for(receive(), timeout)


class DirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = Directory()
        self.server = TestServer(self.directory.app())
        await self.server.start_server()
        self.http = ClientSession()

    async def asyncTearDown(self):
        await self.http.close()
        await self.server.close()

    async def test_room_ownership_roster_avatars_and_expiry(self):
        url = str(self.server.make_url("/rooms"))
        async with self.http.post(url, json={"host": "127.0.0.1", "port": 5040,
                "title": "測試小聚", "capacity": 4}) as r:
            self.assertEqual(r.status, 201)
            created = await r.json()
        rid = created["room"]["id"]
        self.assertNotIn("token", created["room"])
        async with self.http.patch(url + "/" + rid, json={"phase": "LOBBY"}) as r:
            self.assertEqual(r.status, 403)
        headers = {"Authorization": "Bearer " + created["token"]}
        async with self.http.patch(url + "/" + rid, headers=headers,
                json={"phase": "LOBBY", "game_id": "g1", "roster": [{"id": "p1", "name": "甲"}]}) as r:
            self.assertEqual(r.status, 200)
        async with self.http.post(url + f"/{rid}/avatar", json={"player_id": "p2", "name": "陌生人", "avatar": DEFAULT}) as r:
            self.assertEqual(r.status, 409)
        custom = {**DEFAULT, "hair": "mohawk", "shirtColor": "red"}
        async with self.http.post(url + f"/{rid}/avatar", json={"player_id": "p1", "name": "甲", "avatar": custom}) as r:
            self.assertEqual(r.status, 200)
        async with self.http.get(url + "/" + rid) as r:
            room = (await r.json())["room"]
            self.assertEqual(room["avatars"]["p1"], custom)
        self.directory.rooms[rid]["expires"] = time.monotonic() - 1
        async with self.http.get(url) as r:
            self.assertEqual((await r.json())["rooms"], [])

    async def test_invalid_catalog_values_use_default(self):
        self.assertEqual(normalize({"version": 99, "hair": "mohawk"}), DEFAULT)
        self.assertEqual(normalize({"version": 1, "hair": "https://untrusted/evil.svg"})["hair"], DEFAULT["hair"])


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hub = Hub(SimpleNamespace(directory="", port=0, no_browser=True))
        self.server = TestServer(self.hub.app())
        await self.server.start_server()
        self.http = ClientSession(cookie_jar=CookieJar(unsafe=True))
        async with self.http.get(self.server.make_url("/")) as response:
            self.assertEqual(response.status, 200)
        self.ws = await self.http.ws_connect(self.server.make_url("/ws"))
        await until(self.ws, lambda d: d["event"] == "hello")
        await self.ws.send_json({"op": "profile", "name": "G07-測試者", "team": "G07", "avatar": DEFAULT})
        await until(self.ws, lambda d: d["event"] == "profile")

    async def asyncTearDown(self):
        await self.ws.close()
        await self.http.close()
        await self.server.close()

    async def test_cross_origin_control_is_rejected(self):
        with self.assertRaises(WSServerHandshakeError):
            await self.http.ws_connect(self.server.make_url("/ws"), origin="https://unrelated.example")

    async def test_browser_player_completes_a_real_ai_game(self):
        await self.ws.send_json({"op": "create", "title": "整合測試", "players": 2, "bots": 1,
                                 "port": free_port(), "public_host": "127.0.0.1"})
        created = await until(self.ws, lambda d: d["event"] == "created")
        room = created["room"]
        self.assertTrue(room.get("id"))
        await self.ws.send_json({"op": "join", "host": room["host"], "port": room["port"], "room_id": room["id"]})
        cands = {}
        seen_reveal = seen_feedback = seen_guess = False
        async def play():
            nonlocal seen_reveal, seen_feedback, seen_guess
            while True:
                d = await self.ws.receive_json()
                if d["event"] == "notice" and d.get("level") == "error":
                    self.fail(d["text"])
                if d["event"] == "protocol":
                    m = d["message"]
                    if m["type"] == "GAME_START":
                        for p in m["players"]:
                            if p["name"].startswith("BOT-"):
                                cands[p["id"]] = list(bc.ALL_NUMBERS)
                    elif m["type"] == "TURN_RESULT":
                        for r in m["results"]:
                            if r["player"] in cands:
                                cands[r["player"]] = [n for n in cands[r["player"]] if bc.score(m["guess"], n) == (r["a"], r["b"])]
                    elif m["type"] == "TURN":
                        prompt = next(iter(self.hub.peers)).client.prompt
                        self.assertTrue(prompt is None or prompt["kind"] != "commit",
                                        "The secret entry must close when play starts")
                    elif m["type"] == "REVEALED":
                        self.assertEqual(m["verdict"], "OK")
                        seen_reveal = True
                    elif m["type"] == "GAME_OVER":
                        self.assertEqual(m["reason"], "LAST_PLAYER")
                        self.assertEqual(len(m["ranking"]), 2)
                        self.assertTrue(all(r["status"] != "DQ" for r in m["ranking"]))
                        return
                if d["event"] == "prompt" and d.get("prompt") and not d["prompt"].get("submitted"):
                    p = d["prompt"]
                    if p["kind"] == "commit":
                        await self.ws.send_json({"op": "action", "kind": "commit", "value": "0275"})
                    elif p["kind"] == "feedback":
                        seen_feedback = True
                        await self.ws.send_json({"op": "action", "kind": "feedback", "a": p["a"], "b": p["b"]})
                    elif p["kind"] == "guess":
                        seen_guess = True
                        candidates = next(iter(cands.values()))
                        await self.ws.send_json({"op": "action", "kind": "guess", "value": candidates[0]})
        await asyncio.wait_for(play(), 40)
        self.assertTrue(seen_reveal and seen_feedback and seen_guess)

    async def test_external_standard_client_and_avatar_sync(self):
        await self.ws.send_json({"op": "create", "title": "混合客戶端", "players": 4, "bots": 0,
                                 "port": free_port(), "public_host": "127.0.0.1"})
        room = (await until(self.ws, lambda d: d["event"] == "created"))["room"]
        await self.ws.send_json({"op": "join", "host": room["host"], "port": room["port"], "room_id": room["id"]})
        welcome = await until(self.ws, lambda d: d["event"] == "protocol" and d["message"]["type"] == "WELCOME")
        me = welcome["message"]["player_id"]
        reader, writer = await asyncio.open_connection("127.0.0.1", room["port"])
        try:
            writer.write(bc.encode({"type": "HELLO", "protocol": "BC/1.0", "name": "他組玩家", "team": "G08", "kind": "human"}))
            await writer.drain()
            other = bc.decode_line(await asyncio.wait_for(reader.readline(), 4))[0]
            self.assertEqual(other["type"], "WELCOME")
            await until(self.ws, lambda d: d["event"] == "protocol" and d["message"]["type"] == "LOBBY" and len(d["message"]["players"]) == 2)
            avatars = (await until(self.ws, lambda d: d["event"] == "avatars" and me in d["avatars"]))["avatars"]
            self.assertEqual(avatars[me], DEFAULT)
            self.assertNotIn(other["player_id"], avatars)
            # Stop the directory: direct TCP and the local GUI continue to chat.
            self.hub.directory_url = "http://127.0.0.1:1"
            await self.ws.send_json({"op": "action", "kind": "chat", "text": "目錄離線仍可聊天"})
            await until(self.ws, lambda d: d["event"] == "protocol" and d["message"]["type"] == "CHAT")
            # A gesture is a readable standard CHAT, even with no cosmetic service.
            await self.ws.send_json({"op": "action", "kind": "interaction", "action": "wave", "target": other["player_id"]})
            gesture = await until(self.ws, lambda d: d["event"] == "protocol" and d["message"]["type"] == "CHAT" and "揮了揮手" in d["message"]["text"])
            self.assertEqual(gesture["message"]["text"], "向「他組玩家」揮了揮手：你好！")
            async def standard_receives_gesture():
                while True:
                    msg = bc.decode_line(await reader.readline())[0]
                    if msg and msg["type"] == "CHAT" and "揮了揮手" in msg["text"]:
                        return msg
            visible = await asyncio.wait_for(standard_receives_gesture(), 4)
            self.assertEqual(visible, {"type": "CHAT", "from": me, "text": "向「他組玩家」揮了揮手：你好！"})
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_two_launchers_share_directory_and_custom_avatars(self):
        other_hub = Hub(SimpleNamespace(directory=self.hub.directory_url, port=0, no_browser=True))
        other_server = TestServer(other_hub.app())
        await other_server.start_server()
        async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as http:
            try:
                async with http.get(other_server.make_url("/")) as r:
                    self.assertEqual(r.status, 200)
                async with http.ws_connect(other_server.make_url("/ws")) as other_ws:
                    await until(other_ws, lambda d: d["event"] == "hello")
                    custom = {**DEFAULT, "body": "female", "face": "female", "hair": "pigtails",
                              "shirt": "dress", "shirtColor": "pink", "hat": "tiara"}
                    await other_ws.send_json({"op": "profile", "name": "G08-另一台啟動器", "team": "G08", "avatar": custom})
                    await until(other_ws, lambda d: d["event"] == "profile")
                    await self.ws.send_json({"op": "create", "title": "共用目錄測試", "players": 4, "bots": 0,
                        "port": free_port(), "public_host": "127.0.0.1"})
                    room = (await until(self.ws, lambda d: d["event"] == "created"))["room"]
                    listing = await until(other_ws, lambda d: d["event"] == "rooms" and any(r["id"] == room["id"] for r in d["rooms"]))
                    self.assertEqual(listing["rooms"][0]["title"], "共用目錄測試")
                    for ws in (self.ws, other_ws):
                        await ws.send_json({"op": "join", "host": room["host"], "port": room["port"], "room_id": room["id"]})
                    avatars = (await until(self.ws, lambda d: d["event"] == "avatars" and len(d["avatars"]) == 2))["avatars"]
                    self.assertIn(custom, avatars.values())
                    self.assertIn(DEFAULT, avatars.values())
                    self.assertIsNone(other_hub.hosted)
                    walk = await until(other_ws, lambda d: d["event"] == "walk" and d.get("online") and len(d.get("positions", {})) == 2)
                    my_peer = next(iter(self.hub.peers))
                    async def wait_for_walk_connection():
                        while not my_peer.walk_socket or my_peer.walk_socket.closed:
                            await asyncio.sleep(.02)
                    await asyncio.wait_for(wait_for_walk_connection(), 4)
                    my_player = my_peer.client.me
                    start = walk["positions"][my_player]
                    await asyncio.sleep(.12)
                    await self.ws.send_json({"op": "move", "x": start["x"] + 16, "y": start["y"], "direction": "right", "moving": True})
                    moved = await until(other_ws, lambda d: d["event"] == "walk" and d.get("positions", {}).get(my_player, {}).get("x") == start["x"] + 16)
                    self.assertTrue(moved["positions"][my_player]["moving"])
                    other_player = next(iter(other_hub.peers)).client.me
                    await self.ws.send_json({"op": "action", "kind": "interaction", "action": "cheers", "target": other_player})
                    synced = await until(other_ws, lambda d: d["event"] == "protocol" and d["message"]["type"] == "CHAT")
                    self.assertEqual(synced["message"]["text"], "向「G08-另一台啟動器」舉杯：祝你有一場好局！")
            finally:
                await other_server.close()


if __name__ == "__main__":
    unittest.main()
