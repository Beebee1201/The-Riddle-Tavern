"""Use an actual TCP game, then edit individual records to test the offline checker."""
import asyncio
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import bc
from tools.verify_logs import verify


class LogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.clients = root / "players"
        server = bc.Server(SimpleNamespace(
            host="127.0.0.1", players=2, bots=0, log_dir=root / "server", guess_timeout=5, feedback_timeout=5,
            commit_timeout=5, reveal_timeout=5, max_turns=1, max_skips=3))
        server.say = Mock()
        listener = await asyncio.start_server(server.handle_conn, "127.0.0.1", 0, limit=bc.MAX_LINE)
        port = listener.sockets[0].getsockname()[1]

        class FixedAI(bc.AIClient):
            async def do_commit(self):
                await self.commit_secret("0275")

            def choose_guess(self):
                return "0927"

        players = [FixedAI(SimpleNamespace(host="127.0.0.1", port=port, team="TEST", name=name,
                           quiet=True, client_log_dir=self.clients)) for name in ("甲", "乙")]
        async with listener:
            try:
                await asyncio.wait_for(asyncio.gather(server.run_game(), *(p.run() for p in players)), 10)
            finally:
                if server.logf:
                    server.logf.close()
        self.path, = (root / "server").glob("*.jsonl")
        self.rows = [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def save(self):
        self.path.write_text("".join(json.dumps(r) + "\n" for r in self.rows), encoding="utf-8")

    def test_both_sides_and_tied_ranking(self):
        logs = list(self.clients.glob("*.jsonl"))
        self.assertEqual(len(logs), 2)
        for path in [self.path, *logs]:
            self.assertIn("MAX_TURNS", verify(path))
        self.assertEqual([p["rank"] for p in self.rows[-1]["msg"]["ranking"]], [1, 1])

    def test_incomplete_and_malformed(self):
        self.rows.pop()
        self.save()
        with self.assertRaisesRegex(ValueError, "GAME_OVER"):
            verify(self.path)
        self.rows.pop()
        self.save()
        with self.assertRaisesRegex(ValueError, "未完成"):
            verify(self.path)
        self.rows[0]["ts"] = True
        self.save()
        with self.assertRaisesRegex(ValueError, "第 1 行"):
            verify(self.path)

    def test_tampered_feedback_reveal_or_ranking(self):
        original = self.path.read_bytes()
        for kind, field, value in [
                ("FEEDBACK", "a", 0), ("FEEDBACK", "a", True),
                ("TURN_RESULT", "eliminated", ["p1"]),
                ("REVEALED", "verdict", "BAD_COMMIT"), ("REVEALED", "bad_turns", [1]),
                ("REVEAL", "salt", "0" * 32), ("GAME_OVER", "turns", 2),
                ("GAME_OVER", "ranking", []), ("TURN", "guesser", "p3")]:
            with self.subTest(kind=kind, field=field):
                self.rows = [json.loads(line) for line in original.splitlines()]
                for r in self.rows:
                    if r["msg"]["type"] == kind:
                        r["msg"][field] = value
                self.save()
                with self.assertRaises(ValueError):
                    verify(self.path)

    def test_missing_or_conflicting_broadcast(self):
        result = next(r for r in self.rows if r["msg"]["type"] == "TURN_RESULT")
        result["msg"]["guess"] = "1234"
        self.save()
        with self.assertRaisesRegex(ValueError, "廣播"):
            verify(self.path)
        self.rows.remove(result)
        self.save()
        with self.assertRaisesRegex(ValueError, "缺少"):
            verify(self.path)

    def test_overflow_requires_matching_raw_record(self):
        peer = "127.0.0.1:40000"
        self.rows.insert(0, dict(ts=1, dir="send", peer=peer,
                                msg=dict(type="ERROR", code="LINE_TOO_LONG", fatal=True, message="過長")))
        self.save()
        with self.assertRaisesRegex(ValueError, "缺少原始輸入"):
            verify(self.path)
        self.rows.insert(0, dict(ts=1, dir="recv", peer=peer, msg=bc.raw_message(b"x" * 5000)))
        self.save()
        self.assertIn("MAX_TURNS", verify(self.path))

    def test_rejected_guess_can_have_chat_ping_or_pong_before_error(self):
        path = next(p for p in self.clients.glob("*.jsonl") if any(
            r["dir"] == "send" and r["msg"].get("type") == "GUESS"
            for r in map(json.loads, p.read_text(encoding="utf-8").splitlines())))
        original = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        me = next(r["msg"]["player_id"] for r in original if r["msg"].get("type") == "WELCOME")
        other = "p2" if me == "p1" else "p1"
        at = next(i for i, r in enumerate(original) if r["dir"] == "send" and r["msg"].get("type") == "GUESS")
        bad = copy.deepcopy(original[at])
        bad["msg"]["guess"] = "1123"
        def row(direction, message):
            return dict(ts=bad["ts"], dir=direction, peer="server", msg=message)
        error = row("recv", dict(type="ERROR", code="INVALID_VALUE", fatal=False, message="重複數字"))
        side_channels = [
            [row("recv", {"type": "CHAT", "from": other, "text": "hello"})],
            [row("recv", dict(type="PING", nonce="ping")), row("send", dict(type="PONG", nonce="ping"))],
            [row("send", dict(type="PING", nonce="pong")), row("recv", dict(type="PONG", nonce="pong"))],
        ]
        for noise in side_channels:
            with self.subTest(noise=noise):
                rows = original[:at] + [bad] + noise + [error] + original[at:]
                path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
                self.assertIn("MAX_TURNS", verify(path))

    def test_chat_error_does_not_reject_an_inflight_valid_guess(self):
        path = next(p for p in self.clients.glob("*.jsonl") if any(
            r["dir"] == "send" and r["msg"].get("type") == "GUESS"
            for r in map(json.loads, p.read_text(encoding="utf-8").splitlines())))
        original = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        at = next(i for i, r in enumerate(original) if r["dir"] == "send" and r["msg"].get("type") == "GUESS")
        chat = dict(ts=original[at]["ts"], dir="send", peer="server", msg=dict(type="CHAT", text=""))
        error = dict(ts=chat["ts"], dir="recv", peer="server",
                     msg=dict(type="ERROR", code="INVALID_VALUE", fatal=False, message="聊天不可為空"))
        rows = original[:at] + [chat, original[at], error] + original[at+1:]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.assertIn("MAX_TURNS", verify(path))

    def test_late_stale_or_wrong_phase_request_keeps_accepted_guess(self):
        path = next(p for p in self.clients.glob("*.jsonl") if any(
            r["dir"] == "send" and r["msg"].get("type") == "GUESS"
            for r in map(json.loads, p.read_text(encoding="utf-8").splitlines())))
        original = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        at = next(i for i, r in enumerate(original) if r["dir"] == "send" and r["msg"].get("type") == "GUESS")
        for request, code in [
                ({"type": "GUESS", "turn_id": 0, "guess": "1234"}, "STALE_TURN"),
                ({"type": "COMMIT", "commit": "a" * 64}, "UNEXPECTED"),
                (copy.deepcopy(original[at]["msg"]), "UNEXPECTED")]:
            with self.subTest(request=request, code=code):
                late = dict(ts=original[at]["ts"], dir="send", peer="server", msg=request)
                error = dict(ts=late["ts"], dir="recv", peer="server",
                             msg=dict(type="ERROR", code=code, fatal=False, message="rejected"))
                rows = original[:at+1] + [late, error] + original[at+1:]
                path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
                self.assertIn("MAX_TURNS", verify(path))
