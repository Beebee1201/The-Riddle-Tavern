import unittest

from aiohttp import ClientSession, WSMsgType
from aiohttp.test_utils import TestServer

from bcweb.directory import Directory
from bcweb.walking import clear_path, spawn, valid_move, walkable


class GeometryTests(unittest.TestCase):
    def test_walls_furniture_speed_and_malformed_steps(self):
        for index in range(6):
            self.assertTrue(walkable(spawn(index)["x"], spawn(index)["y"]))
        start = spawn(0)
        self.assertIsNotNone(valid_move({**start, "x": 218, "moving": True}, start, .1))
        for invalid in ({**start, "x": 950}, {**start, "x": True}, {**start, "x": float("nan")},
                        {**start, "x": 700}, {**start, "direction": "diagonal"}, {**start, "moving": 1}):
            self.assertIsNone(valid_move(invalid, start, .1))
        self.assertFalse(walkable(400, 350))
        self.assertFalse(clear_path({"x": 300, "y": 350}, {"x": 650, "y": 350}))


class WalkingDirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = Directory()
        self.server = TestServer(self.directory.app())
        await self.server.start_server()
        self.http = ClientSession()
        async with self.http.post(self.server.make_url("/rooms"), json={"host": "127.0.0.1", "port": 15040, "title": "走動測試", "capacity": 4}) as r:
            result = await r.json()
        self.rid = result["room"]["id"]
        self.headers = {"Authorization": "Bearer " + result["token"]}
        self.roster = [{"id": "p1", "name": "甲"}, {"id": "p2", "name": "乙"}]
        await self.update("LOBBY")

    async def asyncTearDown(self):
        await self.http.close()
        await self.server.close()

    async def update(self, phase, roster=None):
        async with self.http.patch(self.server.make_url(f"/rooms/{self.rid}"), headers=self.headers,
                                   json={"phase": phase, "game_id": "g1", "roster": self.roster if roster is None else roster}) as r:
            self.assertEqual(r.status, 200)

    async def connect(self, pid, name):
        ws = await self.http.ws_connect(self.server.make_url(f"/rooms/{self.rid}/walk"))
        await ws.send_json({"player_id": pid, "name": name})
        state = await ws.receive_json(timeout=3)
        self.assertEqual(state["type"], "state")
        return ws, state

    async def test_live_movement_is_shared_and_stops_when_game_starts(self):
        a, state = await self.connect("p1", "甲")
        b, _ = await self.connect("p2", "乙")
        try:
            point = {**state["positions"]["p1"], "x": 218, "moving": True, "direction": "right"}
            self.directory.walk_clocks[(self.rid, "p1")] -= .2
            await a.send_json(point)
            for ws in (a, b):
                self.assertEqual((await ws.receive_json(timeout=3))["positions"]["p1"], point)
            self.directory.walk_clocks[(self.rid, "p1")] -= 1
            snapshot = self.directory.walk_state(self.directory.rooms[self.rid])
            self.assertFalse(snapshot["positions"]["p1"]["moving"], "An idle/background tab must stop its walk animation")
            await self.update("COMMIT")
            for ws in (a, b):
                stopped = await ws.receive_json(timeout=3)
                self.assertEqual(stopped["phase"], "COMMIT")
                self.assertFalse(stopped["positions"]["p1"]["moving"])
            await a.send_json({**point, "x": 230})
            self.assertEqual((await a.receive_json(timeout=3))["positions"]["p1"]["x"], 218)
        finally:
            await a.close()
            await b.close()

    async def test_unknown_player_invalid_coordinates_and_roster_cleanup(self):
        rejected = await self.http.ws_connect(self.server.make_url(f"/rooms/{self.rid}/walk"))
        await rejected.send_json({"player_id": [], "name": "陌生人"})
        self.assertEqual((await rejected.receive(timeout=3)).type, WSMsgType.CLOSE)
        await rejected.close()
        ws, state = await self.connect("p1", "甲")
        try:
            self.directory.walk_clocks[(self.rid, "p1")] -= .2
            await ws.send_json({"x": 400, "y": 350, "direction": "down", "moving": True})
            self.assertEqual((await ws.receive_json(timeout=3))["positions"], state["positions"])
            await self.update("LOBBY", self.roster[:1])
            snapshot = await ws.receive_json(timeout=3)
            self.assertNotIn("p2", snapshot["positions"])
        finally:
            await ws.close()
