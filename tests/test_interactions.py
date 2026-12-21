import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bcweb.app import BrowserClient
from bcweb.interactions import CATALOG, message


class InteractionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.players = {"p1": {"id": "p1", "name": "小栗"}, "p2": {"id": "p2", "name": "旅人{name}"}}

    async def test_all_actions_are_normal_readable_chat_and_rate_limited(self):
        client = BrowserClient(SimpleNamespace(), "127.0.0.1", 5040, "小栗", "G01")
        client.me, client.players = "p1", self.players
        client.send = AsyncMock()
        for index, action in enumerate(CATALOG):
            with patch("bcweb.app.time.monotonic", return_value=100 + index * 2):
                await client.action({"kind": "interaction", "action": action, "target": "p2"})
                with self.assertRaisesRegex(ValueError, "稍等"):
                    await client.action({"kind": "interaction", "action": action})
        self.assertEqual(client.send.await_count, len(CATALOG))
        for call in client.send.await_args_list:
            payload = call.args[0]
            self.assertEqual(set(payload), {"type", "text"})
            self.assertEqual(payload["type"], "CHAT")
            self.assertIn("旅人{name}", payload["text"])
            self.assertLessEqual(len(payload["text"]), 200)

    async def test_invalid_actions_and_targets_never_send(self):
        client = BrowserClient(SimpleNamespace(), "127.0.0.1", 5040, "小栗", "G01")
        client.me, client.players = "p1", self.players
        client.send = AsyncMock()
        for action, target in [("GUESS", None), ({}, None), ("wave", "absent"), ("wave", "p1"), ("clap", [])]:
            with self.assertRaises(ValueError):
                await client.action({"kind": "interaction", "action": action, "target": target})
        client.me = None
        with self.assertRaises(ValueError):
            await client.action({"kind": "interaction", "action": "wave"})
        client.send.assert_not_awaited()
        self.assertEqual(message("wave", None, self.players, "p1"), "向大家揮了揮手：你好！")

    async def test_fast_turn_transition_does_not_restore_an_old_prompt(self):
        peer = SimpleNamespace(emit=Mock())
        client = BrowserClient(peer, "127.0.0.1", 5040, "小栗", "G01")
        client.prompt = {"kind": "guess", "turn_id": 7}
        client.deadline = float("inf")
        async def next_turn_arrives(payload):
            client.prompt = None
        client.send = AsyncMock(side_effect=next_turn_arrives)
        await client.action({"kind": "guess", "value": "0123"})
        self.assertIsNone(client.prompt)
        client.send.assert_awaited_once_with({"type": "GUESS", "turn_id": 7, "guess": "0123"})
        peer.emit.assert_not_called()

    async def test_accepted_guess_stays_closed_after_chat_error(self):
        client = BrowserClient(SimpleNamespace(emit=Mock()), "127.0.0.1", 5040, "小栗", "G01")
        client.me, client.send = "p1", AsyncMock()
        client.set_prompt("guess", 60, turn_id=7)
        await client.action({"kind": "guess", "value": "0927"})
        await client.handle({"type": "GUESS_MADE", "turn_id": 7, "guesser": "p1",
                             "responders": ["p2"], "guess": "0927"})
        await client.handle({"type": "ERROR", "code": "INVALID_VALUE", "message": "CHAT", "fatal": False})
        self.assertIsNone(client.prompt)
        with self.assertRaises(ValueError):
            await client.action({"kind": "guess", "value": "0275"})
        client.send.assert_awaited_once()

    async def test_lobby_during_play_preserves_participants_and_input(self):
        peer = SimpleNamespace(emit=Mock())
        client = BrowserClient(peer, "127.0.0.1", 5040, "小栗", "G01")
        client.phase, client.players = "PLAY", self.players.copy()
        client.set_prompt("guess", 60, turn_id=7)
        peer.emit.reset_mock()
        await client.handle({"type": "LOBBY", "max_players": 2, "players": []})
        self.assertEqual(client.players, self.players)
        self.assertEqual(client.prompt["turn_id"], 7)
        peer.emit.assert_not_called()
