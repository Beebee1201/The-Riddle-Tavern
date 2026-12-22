"""Public deployment boundaries: ownership, socket targets, browser isolation."""
import asyncio
import json
from pathlib import Path
import socket
import tempfile
from types import SimpleNamespace
import unittest

from aiohttp import ClientSession, WSServerHandshakeError
from aiohttp.test_utils import TestServer

import bc
from bcweb.avatars import DEFAULT
from bcweb.cloud import CloudHub
from test_app import until


def free_range(count=2):
    for _ in range(50):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            start = probe.getsockname()[1]
        opened = []
        try:
            for port in range(start, start + count):
                probe = socket.socket()
                opened.append(probe)
                probe.bind(('127.0.0.1', port))
            return start
        except OSError:
            pass
        finally:
            for probe in opened:
                probe.close()
    raise RuntimeError('No free port range')


class CloudTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        args = SimpleNamespace(port=8088, public_origin='https://tavern.test',
                               public_host='129.146.192.54', room_port_start=free_range(),
                               room_count=2, directory_port=0, log_dir=self.folder.name)
        self.hub = CloudHub(args)
        self.server = TestServer(self.hub.app())
        await self.server.start_server()
        self.http = ClientSession()
        async with self.http.get(self.server.make_url('/'), headers={'Host': 'tavern.test'}) as response:
            self.assertEqual(response.status, 200)
            cookie = response.cookies['bc_web']
            self.assertTrue(cookie['secure'])
            self.assertTrue(cookie['httponly'])
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
            self.headers = {'Host': 'tavern.test', 'Cookie': f'bc_web={cookie.value}'}
        self.sockets = []

    async def asyncTearDown(self):
        for ws in self.sockets:
            await ws.close()
        await self.http.close()
        await self.server.close()
        self.folder.cleanup()

    async def player(self, name):
        ws = await self.http.ws_connect(self.server.make_url('/ws'), origin=self.hub.origin, headers=self.headers)
        self.sockets.append(ws)
        hello = await until(ws, lambda d: d['event'] == 'hello')
        self.assertTrue(hello['cloud'])
        self.assertEqual(hello['directory'], '')
        await ws.send_json({'op': 'profile', 'name': name, 'team': 'G07', 'avatar': DEFAULT})
        await until(ws, lambda d: d['event'] == 'profile')
        return ws

    async def create(self, ws, title, players=4, bots=0):
        await ws.send_json({'op': 'create', 'title': title, 'players': players, 'bots': bots,
                            'port': 22, 'public_host': '169.254.169.254'})
        room = (await until(ws, lambda d: d['event'] == 'created'))['room']
        self.assertEqual(room['host'], self.hub.public_host)
        self.assertIn(room['port'], self.hub.ports)
        return room

    async def test_origin_host_cookie_and_capacity_boundaries(self):
        for headers, origin in ((self.headers, 'https://evil.test'),
                                ({'Host': 'tavern.test'}, self.hub.origin),
                                ({**self.headers, 'Host': 'evil.test'}, self.hub.origin),
                                ({'Host': 'tavern.test', 'Cookie': 'bc_web=forged'}, self.hub.origin)):
            with self.assertRaises(WSServerHandshakeError) as error:
                await self.http.ws_connect(self.server.make_url('/ws'), headers=headers, origin=origin)
            self.assertEqual(error.exception.status, 403)
        await self.player('G07-owner')
        self.hub.MAX_PEERS = 1
        with self.assertRaises(WSServerHandshakeError) as error:
            await self.http.ws_connect(self.server.make_url('/ws'), headers=self.headers, origin=self.hub.origin)
        self.assertEqual(error.exception.status, 429)

    async def test_room_ownership_pool_and_private_targets(self):
        one = await self.player('G07-one')
        two = await self.player('G07-two')
        room1 = await self.create(one, '第一桌')
        await two.send_json({'op': 'close_room'})
        denied = await two.receive_json()
        while denied.get('event') != 'notice':
            denied = await two.receive_json()
        self.assertIn('只有開房者', denied['text'])
        self.assertIn(room1['port'], self.hub.rooms)
        room2 = await self.create(two, '第二桌')
        self.assertNotEqual(room1['port'], room2['port'])
        peer = next(p for p in self.hub.peers if p.profile['name'] == 'G07-one')
        for host, port, rid in [('169.254.169.254', 80, None), ('127.0.0.1', 3306, None),
                                ('example.com', 5040, None), (self.hub.public_host, 22, None),
                                (self.hub.public_host, room2['port'], room1['id'])]:
            with self.assertRaises(ValueError):
                await self.hub.resolve_target(peer, host, port, rid)
        await one.send_json({'op': 'directory', 'url': 'http://169.254.169.254'})
        denied = await one.receive_json()
        while denied.get('event') != 'notice':
            denied = await one.receive_json()
        self.assertIn('不需要另外設定', denied['text'])
        await one.close()
        async def wait_closed():
            while room1['port'] in self.hub.rooms:
                await asyncio.sleep(.02)
        await asyncio.wait_for(wait_closed(), 4)
        self.assertIn(room2['port'], self.hub.rooms)

    async def test_owner_closes_lobby_with_connected_players_and_bot(self):
        owner = await self.player('G07-owner')
        guest = await self.player('G07-guest')
        room = await self.create(owner, '關房測試', players=4, bots=1)
        for ws in (owner, guest):
            await ws.send_json({'op': 'join', 'host': room['host'], 'port': room['port'], 'room_id': room['id']})
            await until(ws, lambda d: d['event'] == 'protocol' and d['message']['type'] == 'WELCOME')
        await until(owner, lambda d: d['event'] == 'host' and d['room'] and
                    d['room']['phase'] == 'LOBBY' and len(d['room']['roster']) == 3)

        await owner.send_json({'op': 'close_room'})
        for ws in (owner, guest):
            await until(ws, lambda d: d['event'] == 'connection' and not d['connected'])
        await until(owner, lambda d: d['event'] == 'host' and d['room'] is None)
        await until(owner, lambda d: d['event'] == 'left')
        self.assertNotIn(room['port'], self.hub.rooms)
        async with self.hub.http.get(f"{self.hub.directory_url}/rooms/{room['id']}") as response:
            self.assertEqual(response.status, 404)
        new_room = await self.create(owner, '關房後重新開桌')
        self.assertEqual(new_room['port'], room['port'])

    async def test_shared_avatars_walk_and_standard_tcp_player(self):
        owner = await self.player('G07-owner')
        guest = await self.player('G07-guest')
        room = await self.create(owner, '雲端酒館')
        for ws in (owner, guest):
            await ws.send_json({'op': 'join', 'host': room['host'], 'port': room['port'], 'room_id': room['id']})
            await until(ws, lambda d: d['event'] == 'protocol' and d['message']['type'] == 'WELCOME')
        reader, writer = await asyncio.open_connection('127.0.0.1', room['port'])
        try:
            writer.write(bc.encode({'type': 'HELLO', 'protocol': 'BC/1.0', 'name': 'G08-standard', 'team': 'G08', 'kind': 'human'}))
            await writer.drain()
            self.assertEqual(bc.decode_line(await reader.readline())[0]['type'], 'WELCOME')
            await until(owner, lambda d: d['event'] == 'protocol' and d['message']['type'] == 'LOBBY' and len(d['message']['players']) == 3)
            observed = {}
            def ready_state(data):
                if data['event'] == 'avatars' and len(data['avatars']) == 2:
                    observed['avatars'] = data
                if data['event'] == 'walk' and data.get('online') and len(data.get('positions', {})) == 3:
                    observed['walk'] = data
                return len(observed) == 2
            await until(guest, ready_state)
            walk = observed['walk']
            peer = next(p for p in self.hub.peers if p.profile['name'] == 'G07-owner')
            async def ready():
                while not peer.walk_socket:
                    await asyncio.sleep(.02)
            await asyncio.wait_for(ready(), 4)
            start = walk['positions'][peer.client.me]
            await asyncio.sleep(.12)
            await owner.send_json({'op': 'move', **start, 'x': start['x'] + 12, 'moving': True})
            await until(guest, lambda d: d['event'] == 'walk' and d.get('positions', {}).get(peer.client.me, {}).get('x') == start['x'] + 12)
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_browser_secret_stays_in_its_session_and_game_finishes(self):
        ws = await self.player('G07-game')
        outsider = await self.player('G07-outside')
        room = await self.create(ws, '公開 AI 練習', players=2, bots=1)
        await ws.send_json({'op': 'join', 'host': room['host'], 'port': room['port'], 'room_id': room['id']})
        candidates = list(bc.ALL_NUMBERS)
        verdicts = []
        bot_id = None
        async def play():
            nonlocal candidates, bot_id
            while True:
                data = await ws.receive_json()
                if data.get('event') == 'notice' and data.get('level') == 'error':
                    self.fail(data['text'])
                if data.get('event') == 'protocol':
                    message = data['message']
                    if message['type'] == 'GAME_START':
                        bot_id = next(p['id'] for p in message['players'] if p['kind'] == 'ai')
                    elif message['type'] == 'TURN_RESULT' and not message.get('skipped'):
                        for result in message['results']:
                            if result['player'] == bot_id:
                                candidates = [n for n in candidates if bc.score(message['guess'], n) == (result['a'], result['b'])]
                    elif message['type'] == 'REVEALED':
                        verdicts.append(message['verdict'])
                    elif message['type'] == 'GAME_OVER':
                        self.assertEqual(message['reason'], 'LAST_PLAYER')
                        self.assertTrue(verdicts and all(v == 'OK' for v in verdicts))
                        return
                prompt = data.get('prompt') if data.get('event') == 'prompt' else None
                if prompt and not prompt.get('submitted'):
                    if prompt['kind'] == 'commit':
                        await ws.send_json({'op': 'action', 'kind': 'commit', 'value': '0275'})
                    elif prompt['kind'] == 'guess':
                        await ws.send_json({'op': 'action', 'kind': 'guess', 'value': candidates[0]})
                    elif prompt['kind'] == 'feedback':
                        await ws.send_json({'op': 'action', 'kind': 'feedback', 'a': prompt['a'], 'b': prompt['b']})
        await asyncio.wait_for(play(), 40)
        self.assertIsNone(self.hub.client_log_dir)
        # A connected visitor outside this room must not receive its private
        # commit/feedback prompts or any of its game protocol stream.
        while True:
            try:
                data = await asyncio.wait_for(outsider.receive_json(), .1)
            except asyncio.TimeoutError:
                break
            self.assertNotIn(data['event'], ('prompt', 'protocol'))
