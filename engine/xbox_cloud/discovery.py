# Copyright (C) 2026 LotteWS. GNU GPL v3; see LICENSE.
"""Find GTA VI in the title history of the authenticated Xbox account."""
import base64
import json
from urllib.parse import urlencode
from .common import GTA6_TITLE_ID, ToolError, require_gta6, target_metadata


def discover(broker):
    """Existing Windows broker discovery; other games are skipped and never kept."""
    xuid = broker.state['xuid']
    url = f'https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/scid,image,detail'
    games = {}
    seen = set()
    continuation = None
    for _ in range(1000):
        query = {'maxItems': 100}
        if continuation:
            query['continuationToken'] = continuation
        reply = broker.exchange({'command': 'http', 'method': 'GET', 'url': url + '?' + urlencode(query),
                                 'headers': {'x-xbl-contract-version': '2', 'accept-language': 'en-US',
                                             'accept': 'application/json'}, 'body_base64': ''})
        if reply['status'] != 200:
            raise ToolError('Game discovery returned HTTP ' + str(reply['status']))
        payload = json.loads(base64.b64decode(reply['body_base64']))
        if not isinstance(payload.get('titles'), list):
            raise ToolError('Game discovery did not return a titles list')
        for raw in payload['titles']:
            if not isinstance(raw, dict) or str(raw.get('titleId', '')) != GTA6_TITLE_ID:
                continue
            item = {'id': str(raw['titleId']), 'name': str(raw.get('name') or raw['titleId']),
                    'devices': raw.get('devices') if isinstance(raw.get('devices'), list) else [], 'ready': False}
            try:
                target = require_gta6(target_metadata(raw))
                target['xuid'] = xuid
                item.update(ready=True, target=target)
            except ToolError:
                item['reason'] = 'missing_metadata'
            games[item['id']] = item
        continuation = (payload.get('pagingInfo') or {}).get('continuationToken') or payload.get('continuationToken')
        if not continuation:
            return sorted(games.values(), key=lambda game: game['name'].casefold())
        if continuation in seen:
            raise ToolError('Repeated game-list continuation token')
        seen.add(continuation)
    raise ToolError('Game history exceeded the pagination limit')


def discover_device(client, identity):
    """Find only GTA VI in this device-code-authenticated user's Title Hub history."""
    xuid = identity.xuid
    url = f'https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/scid,image,detail'
    games = {}
    seen = set()
    continuation = None
    for _ in range(1000):
        query = {'maxItems': 100}
        if continuation:
            query['continuationToken'] = continuation
        request_url = url + '?' + urlencode(query)
        authorization = identity.token.authorization_header()
        headers = {
            'Authorization': authorization,
            'x-xbl-contract-version': '2',
            'accept-language': 'en-US',
            'accept': 'application/json',
            'Signature': identity.signer.sign_request(
                method='GET', url=request_url, body=b'', authorization=authorization
            ),
        }
        response = client.get(request_url, headers=headers)
        if response.status_code != 200:
            raise ToolError('Game discovery returned HTTP ' + str(response.status_code))
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get('titles'), list):
            raise ToolError('Game discovery did not return a titles list')
        for raw in payload['titles']:
            if not isinstance(raw, dict) or str(raw.get('titleId', '')) != GTA6_TITLE_ID:
                continue
            item = {'id': str(raw['titleId']), 'name': str(raw.get('name') or raw['titleId']),
                    'devices': raw.get('devices') if isinstance(raw.get('devices'), list) else [], 'ready': False}
            try:
                target = require_gta6(target_metadata(raw))
                target['xuid'] = xuid
                item.update(ready=True, target=target)
            except ToolError:
                item['reason'] = 'missing_metadata'
            games[item['id']] = item
        continuation = (payload.get('pagingInfo') or {}).get('continuationToken') or payload.get('continuationToken')
        if not continuation:
            return sorted(games.values(), key=lambda game: game['name'].casefold())
        if continuation in seen:
            raise ToolError('Repeated game-list continuation token')
        seen.add(continuation)
    raise ToolError('Game history exceeded the pagination limit')
