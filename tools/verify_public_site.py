"""End-to-end probe of our own deployed HTTPS/WSS site and public BC port.

Creates a temporary four-seat room: two HTTPS browser-protocol players, one
standard external TCP AI, and one server AI. Closes all owned connections.
"""
import asyncio
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from aiohttp import ClientSession
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bc

ORIGIN = 'https://riddle-tavern.duckdns.org'


async def receive_until(ws, predicate):
    while True:
        data = await asyncio.wait_for(ws.receive_json(), 15)
        if data.get('event') == 'notice' and data.get('level') == 'error':
            raise AssertionError(data['text'])
        if predicate(data):
            return data


class WebPlayer:
    def __init__(self, ws, secret):
        self.ws, self.secret = ws, secret
        self.me = self.result = None
        self.candidates = {}
        self.alive = []
        self.verdicts = []
        self.sent = set()

    async def play(self):
        while not self.result:
            data = await self.ws.receive_json()
            if data.get('event') == 'notice' and data.get('level') == 'error':
                raise AssertionError(data['text'])
            if data.get('event') == 'protocol':
                message = data['message']
                kind = message['type']
                if kind == 'WELCOME':
                    self.me = message['player_id']
                elif kind == 'GAME_START':
                    self.candidates = {p['id']: list(bc.ALL_NUMBERS) for p in message['players'] if p['id'] != self.me}
                elif kind == 'TURN':
                    self.alive = message['alive']
                elif kind == 'TURN_RESULT' and not message.get('skipped'):
                    for row in message['results']:
                        if row['player'] in self.candidates:
                            self.candidates[row['player']] = [n for n in self.candidates[row['player']]
                                if bc.score(message['guess'], n) == (row['a'], row['b'])]
                elif kind == 'REVEALED':
                    self.verdicts.append(message['verdict'])
                elif kind == 'ERROR':
                    raise AssertionError(message['code'])
                elif kind == 'GAME_OVER':
                    self.result = message
            prompt = data.get('prompt') if data.get('event') == 'prompt' else None
            if not prompt or prompt.get('submitted'):
                continue
            key = (prompt['kind'], prompt.get('turn_id'))
            if key in self.sent:
                continue
            self.sent.add(key)
            if prompt['kind'] == 'commit':
                await self.ws.send_json({'op': 'action', 'kind': 'commit', 'value': self.secret})
            elif prompt['kind'] == 'feedback':
                await self.ws.send_json({'op': 'action', 'kind': 'feedback', 'a': prompt['a'], 'b': prompt['b']})
            elif prompt['kind'] == 'guess':
                targets = [c for pid, c in self.candidates.items() if pid in self.alive and c]
                assert targets, 'No surviving target candidates'
                await self.ws.send_json({'op': 'action', 'kind': 'guess', 'value': min(targets, key=len)[0]})


class TCPPlayer(bc.AIClient):
    result = None

    async def handle(self, message):
        if message['type'] == 'GAME_OVER':
            self.result = message
        elif message['type'] == 'ERROR':
            raise AssertionError(message['code'])
        await super().handle(message)


async def main():
    async with ClientSession() as owner, ClientSession() as guest:
        sessions = (owner, guest)
        sockets = []
        for i, http in enumerate(sessions, 1):
            async with http.get(ORIGIN) as response:
                assert response.status == 200
                assert response.cookies['bc_web']['secure']
                assert response.cookies['bc_web']['httponly']
            ws = await http.ws_connect(ORIGIN + '/ws', origin=ORIGIN)
            sockets.append(ws)
            await receive_until(ws, lambda d: d.get('event') == 'hello')
            await ws.send_json({'op': 'profile', 'name': f'G00-WebProbe{i}', 'team': 'G00', 'avatar': {'version': 2}})
            await receive_until(ws, lambda d: d.get('event') == 'profile')
        try:
            await sockets[0].send_json({'op': 'create', 'title': '公開網站互通驗證', 'players': 4, 'bots': 1})
            room = (await receive_until(sockets[0], lambda d: d.get('event') == 'created'))['room']
            players = [WebPlayer(sockets[0], '0275'), WebPlayer(sockets[1], '1386')]
            tasks = []
            try:
                for player in players:
                    await player.ws.send_json({'op': 'join', 'host': room['host'], 'port': room['port'], 'room_id': room['id']})
                    tasks.append(asyncio.create_task(player.play()))
                tcp = TCPPlayer(SimpleNamespace(host=room['host'], port=room['port'], name='G00-ExternalTCP', team='G00', quiet=True))
                tasks.append(asyncio.create_task(tcp.run()))
                await asyncio.wait_for(asyncio.gather(*tasks), 90)
                results = [player.result for player in players] + [tcp.result]
                assert all(results), 'Not all clients received GAME_OVER'
                game = results[0]
                assert all(r['game_id'] == game['game_id'] for r in results)
                assert game['reason'] in ('LAST_PLAYER', 'MAX_TURNS')
                assert len(game['ranking']) == 4
                assert all(r['status'] in ('SURVIVOR', 'GUESSED') for r in game['ranking'])
                assert all(player.verdicts and all(v == 'OK' for v in player.verdicts) for player in players)
                evidence = {'passed': True, 'verified_at_taipei': datetime.now(timezone(timedelta(hours=8))).isoformat(),
                            'site': ORIGIN, 'tcp_endpoint': f"{room['host']}:{room['port']}",
                            'web_players': 2, 'external_tcp_players': 1, 'server_ai': 1,
                            'game_id': game['game_id'], 'reason': game['reason'], 'turns': game['turns'],
                            'ranking': game['ranking'], 'all_web_reveals_ok': True}
                output = Path('test-results/oci-website-game.json')
                output.parent.mkdir(exist_ok=True)
                output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps(evidence, ensure_ascii=False, indent=2))
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            for ws in sockets:
                await ws.close()


if __name__ == '__main__':
    asyncio.run(main())
