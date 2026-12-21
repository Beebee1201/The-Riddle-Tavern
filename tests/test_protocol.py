"""Regressions for protocol boundaries and client connection shutdown."""
import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import bc
from tools.verify_logs import verify


class ServerProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="bc-protocol-")
        self.log_path = Path(self.folder.name) / "game.jsonl"
        self.server = bc.Server(SimpleNamespace(players=6))
        self.server.say = Mock()
        self.server.logf = self.log_path.open("w", encoding="utf-8")
        self.listener = await asyncio.start_server(
            self.server.handle_conn, "127.0.0.1", 0, limit=bc.MAX_LINE)
        self.port = self.listener.sockets[0].getsockname()[1]
        self.writers = []

    async def asyncTearDown(self):
        self.listener.close()
        # Stop accepting first; existing clients must close before wait_closed
        # on modern Python, otherwise teardown waits on its own live sockets.
        for writer in self.writers:
            writer.close()
        await asyncio.gather(*(w.wait_closed() for w in self.writers), return_exceptions=True)
        connections = list(self.server.conns)
        for conn in connections:
            conn.close()
        await asyncio.gather(*(c.writer_task for c in connections), return_exceptions=True)
        await self.listener.wait_closed()
        self.server.logf.close()
        self.folder.cleanup()

    async def connect(self, hello=True, name="測試者"):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.writers.append(writer)
        if hello:
            writer.write(bc.encode({"type": "HELLO", "protocol": "BC/1.0",
                                    "name": name, "team": "TEST", "kind": "human"}))
            await writer.drain()
            self.assertEqual((await self.receive(reader))["type"], "WELCOME")
            self.assertEqual((await self.receive(reader))["type"], "LOBBY")
        return reader, writer

    async def receive(self, reader):
        raw = await asyncio.wait_for(reader.readline(), 3)
        self.assertTrue(raw, "Server closed the connection without a protocol reply")
        self.assertLessEqual(len(raw), bc.MAX_LINE)
        return json.loads(raw)

    async def test_console_start_requires_two_players_in_lobby(self):
        async def send_start():
            terminal = io.StringIO("start\n")
            with patch.object(terminal, "isatty", return_value=True):
                with patch("bc.sys.stdin", terminal), patch("bc.threading.Thread") as thread:
                    self.server.start_console()
                    thread.call_args.kwargs["target"]()
                    await asyncio.sleep(0)

        await self.connect()
        await send_start()
        self.assertFalse(self.server.manual_start)

        await self.connect(name="第二位")
        self.assertFalse(self.server.manual_start)
        self.server.phase = "PLAY"
        await send_start()
        self.assertFalse(self.server.manual_start)

        self.server.phase = "LOBBY"
        await send_start()
        self.assertTrue(self.server.manual_start)

    async def test_error_limit_also_applies_to_fatal_error(self):
        for last, code in [(b"?\n", "BAD_JSON"), (bc.encode({"type": "PING"}), "UNEXPECTED")]:
            reader, writer = await self.connect(hello=False)
            writer.write(b"?\n" * 20 + last)
            await writer.drain()
            for _ in range(20):
                self.assertEqual((await self.receive(reader))["code"], "BAD_JSON")
            self.assertEqual((await self.receive(reader))["code"], code)
            final = await self.receive(reader)
            self.assertEqual(final["code"], "TOO_MANY_ERRORS")
            self.assertTrue(final["fatal"])
            self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")

    async def test_finish_closes_unregistered_connections_and_ignores_late_data(self):
        waiting, writer = await self.connect(hello=False)
        writer.write(b"?\n")
        await self.receive(waiting)
        player, _ = await self.connect()
        self.server.finish("ABORTED", 0, [])
        self.assertEqual((await self.receive(player))["type"], "GAME_OVER")
        self.assertEqual(await asyncio.wait_for(waiting.read(), 2), b"")
        late, _ = await self.connect(hello=False)
        self.assertEqual(await asyncio.wait_for(late.read(), 2), b"")
        self.server.phase = "LOBBY"
        self.server.players = {}
        await self.connect()

    async def test_missing_lf_at_eof_is_logged_and_rejected(self):
        reader, writer = await self.connect()
        raw = bc.encode({"type": "PING", "nonce": "missing-lf"}).rstrip(b"\n")
        writer.write(raw)
        writer.write_eof()
        reply = await self.receive(reader)
        self.assertEqual(reply.get("code"), "BAD_JSON", reply)
        self.assertFalse(reply["fatal"])
        rows = self.log_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(rows[-2])["msg"], bc.raw_message(raw))
        self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")

    async def test_four_a_then_disconnect_before_turn_result_forfeits(self):
        self.server.a = SimpleNamespace(
            host="127.0.0.1", players=3, bots=0, log_dir=self.folder.name, guess_timeout=3,
            feedback_timeout=3, commit_timeout=3, reveal_timeout=3, max_turns=1, max_skips=3)
        self.server.logf.close()

        async def until(reader, kind):
            while True:
                message = await self.receive(reader)
                self.assertNotEqual(message["type"], "ERROR")
                if message["type"] == kind:
                    return message

        async def send(writer, **message):
            writer.write(bc.encode(message))
            await writer.drain()

        with patch("bc.random.shuffle"):
            game = asyncio.create_task(self.server.run_game())
            try:
                guesser, first = await self.connect(name="猜測者")
                leaving, second = await self.connect(name="將斷線者")
                _, third = await self.connect(name="其他回報者")
                for writer, number in [(first, "0123"), (second, "1234"), (third, "5678")]:
                    await send(writer, type="COMMIT", commit=bc.make_commit(number, "0" * 32))
                await until(guesser, "TURN")
                await send(first, type="GUESS", turn_id=1, guess="1234")
                await until(leaving, "GUESS_MADE")
                await send(second, type="FEEDBACK", turn_id=1, a=4, b=0)
                await send(second, type="BYE")
                self.assertEqual(await asyncio.wait_for(leaving.read(), 2), b"")
                await send(third, type="FEEDBACK", turn_id=1, a=0, b=0)
                result = await until(guesser, "TURN_RESULT")
                self.assertEqual(result["forfeited"], ["p2"])
                self.assertEqual(result["eliminated"], [])
                self.assertEqual(result["results"][0], {"player": "p2", "a": 4, "b": 0})
                await until(guesser, "REVEAL_REQUEST")
                await send(first, type="REVEAL", secret="0123", salt="0" * 32)
                await send(third, type="REVEAL", secret="5678", salt="0" * 32)
                ranking = (await until(guesser, "GAME_OVER"))["ranking"]
                self.assertEqual(ranking[-1]["status"], "FORFEIT")
                await game
                path, = Path(self.folder.name).glob("*-????????????.jsonl")
                self.assertIn("MAX_TURNS", verify(path))
            finally:
                if not game.done():
                    game.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await game

    async def test_unknown_large_number_is_ignored_and_logged_as_a_number(self):
        reader, writer = await self.connect()
        writer.write(b'{"type":"PING","extra":1e999}\n')
        await writer.drain()
        self.assertEqual(await self.receive(reader), {"type": "PONG"})
        records = [json.loads(line, parse_float=Decimal) for line in
                   self.log_path.read_text(encoding="utf-8").splitlines()]
        received = [r["msg"] for r in records if r["dir"] == "recv" and "extra" in r["msg"]]
        self.assertEqual(received[0]["extra"], Decimal("1e999"))

    async def test_unknown_surrogate_does_not_disconnect_player(self):
        reader, writer = await self.connect()
        writer.write(b'{"type":"PING","extra":"\\ud800"}\n')
        await writer.drain()
        self.assertEqual(await self.receive(reader), {"type": "PONG"})
        self.assertIn("\\ud800", self.log_path.read_text(encoding="utf-8"))

    async def test_surrogate_name_receives_invalid_value(self):
        reader, writer = await self.connect(hello=False)
        message = {"type": "HELLO", "protocol": "BC/1.0", "name": "\ud800",
                   "team": "TEST", "kind": "human"}
        writer.write((json.dumps(message) + "\n").encode("ascii"))
        await writer.drain()
        reply = await self.receive(reader)
        self.assertEqual(reply["code"], "INVALID_VALUE")
        self.assertTrue(reply["fatal"])

    async def test_long_unknown_type_receives_bounded_error(self):
        reader, writer = await self.connect()
        request = bc.encode({"type": "X" * 4080})
        self.assertLessEqual(len(request), bc.MAX_LINE)
        writer.write(request)
        await writer.drain()
        self.assertEqual((await self.receive(reader))["code"], "UNKNOWN_TYPE")
        writer.write(bc.encode({"type": "PING", "nonce": "still-connected"}))
        await writer.drain()
        self.assertEqual(await self.receive(reader), {"type": "PONG", "nonce": "still-connected"})

    async def test_overlong_line_logged_before_error_without_waiting_for_lf(self):
        for raw in (b"x" * bc.MAX_LINE + b"\n", b"x" * 5000):
            reader, writer = await self.connect(hello=False)
            writer.write(raw)
            await writer.drain()
            reply = await self.receive(reader)
            self.assertEqual(reply["code"], "LINE_TOO_LONG")
            self.assertTrue(reply["fatal"])
            recv, send = [json.loads(line) for line in
                          self.log_path.read_text(encoding="utf-8").splitlines()[-2:]]
            self.assertEqual((recv["dir"], send["dir"]), ("recv", "send"))
            self.assertEqual(recv["peer"], send["peer"])
            self.assertEqual(recv["msg"], {"raw": "x" * bc.MAX_LINE + "…[截斷]"})
            self.assertEqual(send["msg"], reply)
            self.assertEqual(await reader.read(), b"")

    async def test_exact_limit_is_inclusive_and_next_line_is_preserved(self):
        reader, writer = await self.connect()
        raw = b'{"type":"PING"}'.ljust(bc.MAX_LINE - 1) + b"\n"
        writer.write(raw + b'{"type":"PING"}\r\n')
        await writer.drain()
        for _ in range(2):
            self.assertEqual(await self.receive(reader), {"type": "PONG"})

    async def test_ping_and_pong_reject_non_string_nonce(self):
        reader, writer = await self.connect()
        for kind in ("PING", "PONG"):
            for nonce in (123, 1.5, False, None, [], {}):
                with self.subTest(kind=kind, nonce=nonce):
                    writer.write(bc.encode({"type": kind, "nonce": nonce}))
                    await writer.drain()
                    reply = await self.receive(reader)
                    self.assertEqual(reply["code"], "BAD_FIELD")
                    self.assertFalse(reply["fatal"])

    async def test_ping_with_surrogate_string_nonce_can_be_echoed(self):
        reader, writer = await self.connect()
        writer.write(b'{"type":"PING","nonce":"\\ud800"}\n')
        await writer.drain()
        self.assertEqual(await self.receive(reader), {"type": "PONG", "nonce": "\ud800"})


class ClientProtocolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log_dir = Path(folder.name)

    async def run_client(self, client_type, messages):
        client = client_type(SimpleNamespace(host="127.0.0.1", port=5040,
                                            name="測試者", team="TEST", quiet=True,
                                            client_log_dir=self.log_dir))
        client.on_start = Mock()
        client.show = Mock()
        reader = asyncio.StreamReader(limit=bc.MAX_LINE)
        for message in messages:
            reader.feed_data(message if isinstance(message, bytes) else bc.encode(message))
        reader.feed_eof()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        with patch("bc.asyncio.open_connection", new=AsyncMock(return_value=(reader, writer))):
            await client.run()
        sent = [json.loads(call.args[0]) for call in writer.write.call_args_list]
        return client, writer, sent

    async def test_cli_roles_log_each_connection_once_even_when_quiet(self):
        for role in (bc.HumanClient, bc.AIClient):
            messages = [{"type": "WELCOME", "protocol": "BC/1.0", "player_id": "p1"},
                        {"type": "PING", "nonce": "測試"}, {"type": "GAME_OVER",
                         "reason": "ABORTED", "turns": 0, "ranking": []}]
            client, _, sent = await self.run_client(role, messages)
            path, = self.log_dir.glob(f"*{client.kind}*.jsonl")
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(all(r["peer"] == "server" for r in rows))
            self.assertEqual([r["msg"] for r in rows if r["dir"] == "recv"], messages)
            self.assertEqual([r["msg"] for r in rows if r["dir"] == "send"], sent)
            self.assertIsNone(client.logf)
        self.assertEqual(len(list(self.log_dir.iterdir())), 2)

    async def test_invalid_and_overlong_server_input_are_logged(self):
        for role, raw in [(bc.AIClient, b"bad\n"), (bc.HumanClient, b"x" * 5000)]:
            client, _, sent = await self.run_client(role, [raw])
            self.assertEqual(len(sent), 1)
            path, = self.log_dir.glob(f"*{client.kind}*.jsonl")
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["dir"], "recv")
            self.assertEqual(record["msg"], bc.raw_message(raw))

    async def test_unterminated_server_ping_is_not_processed(self):
        raw = b'{"type":"PING"}'
        _, _, sent = await self.run_client(bc.HumanClient, [raw])
        self.assertEqual([msg["type"] for msg in sent], ["HELLO"])
        path, = self.log_dir.glob("*.jsonl")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8").splitlines()[-1])["msg"],
                         bc.raw_message(raw))

    async def test_player_does_not_write_into_a_server_log_directory(self):
        server_log = self.log_dir / "20261221-130000-0123456789ab.jsonl"
        server_log.touch()
        with patch("bc.sys.stderr") as stderr:
            _, _, sent = await self.run_client(bc.AIClient, [{"type": "PING"}])
        self.assertTrue(stderr.write.called)
        self.assertEqual(sent[-1], {"type": "PONG"})
        self.assertEqual(list(self.log_dir.iterdir()), [server_log])

    async def test_server_refuses_a_directory_with_a_renamed_player_log(self):
        player_log = self.log_dir / "saved-player.jsonl"
        player_log.write_text(bc.encode_log("send", "server", {"type": "BYE"}), encoding="utf-8")
        server = bc.Server(SimpleNamespace(log_dir=self.log_dir))
        with self.assertRaises(bc.LogDirectoryConflict):
            await server.run_game()
        self.assertEqual(list(self.log_dir.iterdir()), [player_log])

    async def test_unwritable_log_does_not_stop_a_player(self):
        self.log_dir = self.log_dir / "occupied"
        self.log_dir.touch()
        with patch("bc.sys.stderr") as stderr:
            _, _, sent = await self.run_client(bc.AIClient, [{"type": "PING"}])
            self.assertTrue(stderr.write.called)
            self.assertEqual(sent[-1], {"type": "PONG"})

    async def test_explicitly_disabled_log_does_not_create_files(self):
        client = bc.Client(SimpleNamespace())
        for folder in (None, ""):
            client.open_log(folder)
            client.log("send", {"type": "PING"})
            self.assertIsNone(client.logf)

    async def test_public_host_can_disable_bot_logs_without_changing_cli_default(self):
        args = SimpleNamespace(host="127.0.0.1", port=5040, bots=1, bot_cmd=None,
                               log_dir="logs", bot_client_log_dir=None)
        server = bc.Server(args)
        with patch("bc.asyncio.create_subprocess_exec", new=AsyncMock()) as create:
            await server.spawn_bots()
            self.assertEqual(create.call_args.args[-2:], ("--client-log-dir", ""))
        del args.bot_client_log_dir
        with patch("bc.asyncio.create_subprocess_exec", new=AsyncMock()) as create:
            await server.spawn_bots()
            self.assertNotIn("--client-log-dir", create.call_args.args)

    async def test_cli_roles_reject_unsupported_major_before_processing_more_messages(self):
        for client_type in (bc.HumanClient, bc.AIClient):
            with self.subTest(role=client_type.__name__):
                client, writer, sent = await self.run_client(client_type, [
                    {"type": "WELCOME", "protocol": "BC/2.0", "player_id": "p1"},
                    {"type": "PING", "nonce": "after-major"},
                ])
                self.assertIsNone(client.me)
                self.assertEqual([m["type"] for m in sent], ["HELLO"])
                self.assertTrue(any("版本" in str(c) for c in client.show.call_args_list))
                writer.wait_closed.assert_awaited_once()

    async def test_cli_roles_stop_immediately_after_fatal_error(self):
        for client_type in (bc.HumanClient, bc.AIClient):
            with self.subTest(role=client_type.__name__):
                client, writer, sent = await self.run_client(client_type, [
                    {"type": "WELCOME", "protocol": "BC/1.0", "player_id": "p1"},
                    {"type": "ERROR", "code": "TIMEOUT", "message": "audit", "fatal": True},
                    {"type": "PING", "nonce": "after-fatal"},
                ])
                self.assertTrue(client.finished)
                self.assertEqual([m["type"] for m in sent], ["HELLO"])
                writer.wait_closed.assert_awaited_once()

    async def test_minor_version_unknown_fields_and_nonfatal_errors_keep_working(self):
        client, writer, sent = await self.run_client(bc.Client, [
            {"type": "WELCOME", "protocol": "BC/1.42", "player_id": "p1", "future": 1},
            {"type": "FUTURE_MESSAGE", "extra": True},
            {"type": "ERROR", "code": "INVALID_VALUE", "message": "retry", "fatal": False},
            {"type": "PING", "nonce": "allowed"},
        ])
        self.assertEqual(client.me, "p1")
        self.assertEqual(sent[-1], {"type": "PONG", "nonce": "allowed"})
        writer.wait_closed.assert_awaited_once()

    async def test_connection_refusal_is_reported_without_raising(self):
        for client_type in (bc.HumanClient, bc.AIClient):
            with self.subTest(role=client_type.__name__):
                client = client_type(SimpleNamespace(host="127.0.0.1", port=5040,
                                                    name="測試者", team="TEST", quiet=False))
                client.show = Mock()
                with patch("bc.asyncio.open_connection", new=AsyncMock(side_effect=ConnectionRefusedError("refused"))):
                    await client.run()
                self.assertTrue(any("refused" in str(c) for c in client.show.call_args_list))
