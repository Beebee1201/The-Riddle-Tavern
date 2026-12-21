"""The shared Client IO must not re-enable secret logs in public sessions."""
import asyncio
from decimal import Decimal
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import bc
from bcweb.app import BrowserClient


class BrowserLogTests(unittest.IsolatedAsyncioTestCase):
    async def run_client(self, folder):
        peer = SimpleNamespace(emit=Mock(), hub=SimpleNamespace(client_log_dir=folder))
        client = BrowserClient(peer, '127.0.0.1', 15040, '旅人', 'G07',
                               display_host='tavern.test')
        client.secret, client.salt = '0275', 'a' * 32
        reader = asyncio.StreamReader(limit=bc.MAX_LINE)
        incoming = [bc.encode({'type': 'WELCOME', 'protocol': 'BC/1.0', 'player_id': 'p1'}),
                    b'{"type":"PING","nonce":"test","extra":1e999}\n',
                    bc.encode({'type': 'REVEAL_REQUEST'}),
                    bc.encode({'type': 'GAME_OVER', 'reason': 'ABORTED', 'turns': 0, 'ranking': []})]
        for raw in incoming:
            reader.feed_data(raw)
        reader.feed_eof()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        with patch('bcweb.app.asyncio.open_connection', new=AsyncMock(return_value=(reader, writer))), \
                patch.object(client, 'open_log', wraps=client.open_log) as opened:
            await client.run()
        sent = [json.loads(call.args[0]) for call in writer.write.call_args_list]
        return client, peer, opened, sent, incoming

    async def test_local_logs_preserve_raw_numbers_without_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            client, peer, opened, sent, incoming = await self.run_client(Path(folder))
            opened.assert_called_once_with(Path(folder))
            files = list(Path(folder).glob('*.jsonl'))
            self.assertEqual(len(files), 1)
            rows = [json.loads(line, parse_float=Decimal) for line in files[0].read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(rows), len(sent) + len(incoming))
            self.assertEqual([r['msg'] for r in rows if r['dir'] == 'send'], sent)
            ping = next(r['msg'] for r in rows if r['dir'] == 'recv' and r['msg'].get('type') == 'PING')
            self.assertEqual(ping['extra'], Decimal('1e999'))
            self.assertIsNone(client.logf)
            connected = next(call.kwargs for call in peer.emit.call_args_list
                             if call.args == ('connection',) and call.kwargs['connected'])
            self.assertEqual(connected['host'], 'tavern.test')

    async def test_public_sessions_never_open_player_log_even_for_reveal(self):
        client, _, opened, sent, _ = await self.run_client(None)
        opened.assert_not_called()
        self.assertIsNone(client.logf)
        self.assertIn({'type': 'REVEAL', 'secret': '0275', 'salt': 'a' * 32}, sent)

    async def test_log_failure_notifies_browser_but_keeps_protocol_working(self):
        with tempfile.TemporaryDirectory() as folder:
            blocked = Path(folder) / 'not-a-directory'
            blocked.touch()
            _, peer, _, sent, _ = await self.run_client(blocked)
            self.assertIn({'type': 'PONG', 'nonce': 'test'}, sent)
            notices = [call.kwargs for call in peer.emit.call_args_list if call.args == ('notice',)]
            self.assertTrue(any('日誌' in notice['text'] for notice in notices))

    async def test_public_bot_command_disables_private_logs(self):
        server = bc.Server(SimpleNamespace(host='0.0.0.0', port=15040, bots=1,
                            bot_cmd=None, log_dir='logs', bot_client_log_dir=None))
        with patch('bc.asyncio.create_subprocess_exec', new=AsyncMock()) as start:
            await server.spawn_bots()
        command = start.await_args.args
        self.assertEqual(command[command.index('--client-log-dir') + 1], '')
        self.assertEqual(command[command.index('--host') + 1], '127.0.0.1')
