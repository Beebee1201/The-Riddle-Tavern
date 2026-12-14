"""Regressions for protocol boundaries and client connection shutdown."""
import asyncio
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import bc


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
        await self.listener.wait_closed()
        for writer in self.writers:
            writer.close()
        await asyncio.gather(*(w.wait_closed() for w in self.writers), return_exceptions=True)
        connections = list(self.server.conns)
        for conn in connections:
            conn.close()
        await asyncio.gather(*(c.writer_task for c in connections), return_exceptions=True)
        self.server.logf.close()
        self.folder.cleanup()

    async def connect(self, hello=True):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.writers.append(writer)
        if hello:
            writer.write(bc.encode({"type": "HELLO", "protocol": "BC/1.0",
                                    "name": "測試者", "team": "TEST", "kind": "human"}))
            await writer.drain()
            self.assertEqual((await self.receive(reader))["type"], "WELCOME")
            self.assertEqual((await self.receive(reader))["type"], "LOBBY")
        return reader, writer

    async def receive(self, reader):
        raw = await asyncio.wait_for(reader.readline(), 3)
        self.assertTrue(raw, "Server closed the connection without a protocol reply")
        self.assertLessEqual(len(raw), bc.MAX_LINE)
        return json.loads(raw)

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
    async def run_client(self, client_type, messages):
        client = client_type(SimpleNamespace(host="127.0.0.1", port=5040,
                                            name="測試者", team="TEST", quiet=False))
        client.on_start = Mock()
        client.show = Mock()
        reader = asyncio.StreamReader()
        for message in messages:
            reader.feed_data(bc.encode(message))
        reader.feed_eof()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        with patch("bc.asyncio.open_connection", new=AsyncMock(return_value=(reader, writer))):
            await client.run()
        sent = [json.loads(call.args[0]) for call in writer.write.call_args_list]
        return client, writer, sent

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
