"""Hosted Render safeguards; tests never contact Microsoft or Xbox services."""
from __future__ import annotations

import base64
import io
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
sys.path.insert(0, str(ROOT / 'vendor'))

import app
from xbox_cloud.controller import Controller
from xbox_cloud.common import ToolError
from xbox_cloud.hosted_auth import DeviceIdentity, DeviceLogin, finish_device_login
from xbox_cloud.ms_auth.oauth import DeviceCodePrompt
from xbox_cloud.ms_auth.signing import XboxRequestSigner
from xbox_cloud.ms_auth.xbox import XboxToken
from xbox_cloud.transport import Response, Transport
from test_xbox_cloud import MemoryStorage


class HostedRequestGate(unittest.TestCase):
    HOST = 'savegarage-test.onrender.com'
    USER = 'savegarage'
    PASSWORD = 'a-test-password-that-is-at-least-24-chars'

    def setUp(self):
        self.patches = [
            patch.object(app, 'HOSTED_MODE', True),
            patch.object(app, 'HOSTED_PUBLIC_HOST', self.HOST),
            patch.object(app, 'HOSTED_USER', self.USER),
            patch.object(app, 'HOSTED_PASSWORD', self.PASSWORD),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()

    def request(self, method='GET', **headers):
        basic = base64.b64encode(f'{self.USER}:{self.PASSWORD}'.encode()).decode()
        supplied = {
            'Host': self.HOST,
            'X-Forwarded-Proto': 'https',
            'Authorization': 'Basic ' + basic,
        }
        supplied.update(headers)
        return SimpleNamespace(headers=supplied, command=method)

    def allowed(self, method='GET', **headers):
        return app.H._hosted_access(self.request(method, **headers))

    def test_accepts_only_the_configured_host_and_same_https_origin(self):
        self.assertTrue(self.allowed('POST', Origin='https://' + self.HOST))
        self.assertTrue(self.allowed('GET', Origin='https://' + self.HOST + ':443'))
        self.assertFalse(self.allowed('POST'))
        for host in (self.HOST + ':444', 'attacker@' + self.HOST, self.HOST + '/path'):
            self.assertFalse(self.allowed('GET', Host=host), host)
        for origin in ('https://evil.example', 'http://' + self.HOST,
                       'https://' + self.HOST + ':444', 'https://' + self.HOST + '/path',
                       'https://' + self.HOST + '?x=1', 'https://attacker@' + self.HOST):
            self.assertFalse(self.allowed('POST', Origin=origin), origin)

    def test_requires_tls_and_exact_basic_credentials(self):
        self.assertFalse(self.allowed('GET', **{'X-Forwarded-Proto': 'http'}))
        bad = base64.b64encode(f'{self.USER}:wrong-password'.encode()).decode()
        self.assertFalse(self.allowed('GET', Authorization='Basic ' + bad))
        self.assertFalse(self.allowed('GET', Authorization='Bearer token'))


class HostedIdentityAndTransport(unittest.TestCase):
    @staticmethod
    def token(value='xsts-secret'):
        now = datetime.now(timezone.utc)
        return XboxToken(value, now, now + timedelta(hours=1),
                         {'xui': [{'uhs': 'user-hash', 'xid': '1000', 'gtg': 'Tester'}]})

    def test_device_code_chain_retains_only_xsts_and_proof_key(self):
        signer = XboxRequestSigner()
        prompt = DeviceCodePrompt('ABCD-EFGH', 'private-device-code', 'https://www.microsoft.com/link', 900, 1)
        pending = DeviceLogin(signer, prompt, datetime.now(timezone.utc) + timedelta(minutes=15))
        msa = SimpleNamespace(access_token='private-msa-token')
        device = SimpleNamespace(token='private-device-token')
        user = SimpleNamespace(token='private-user-token')
        xsts = self.token()
        client = object()
        with patch('xbox_cloud.hosted_auth.poll_for_token', return_value=msa) as poll, \
                patch('xbox_cloud.hosted_auth.authenticate_device', return_value=device) as auth_device, \
                patch('xbox_cloud.hosted_auth.authenticate_user', return_value=user) as auth_user, \
                patch('xbox_cloud.hosted_auth.authorize_xsts', return_value=xsts) as authorize:
            identity = finish_device_login(client, pending)
        poll.assert_called_once_with(client, prompt)
        auth_device.assert_called_once_with(client, signer, device_type='Win32', device_version='0.0.0')
        auth_user.assert_called_once_with(client, 'private-msa-token', signer=signer)
        authorize.assert_called_once_with(client, 'private-user-token', device_token='private-device-token', signer=signer)
        self.assertIs(identity.token, xsts)
        self.assertIs(identity.signer, signer)
        self.assertEqual(identity.summary()['xuid'], '1000')
        for secret in ('private-msa-token', 'private-device-token', 'private-user-token', 'private-device-code'):
            self.assertNotIn(secret, repr(identity))
            self.assertNotIn(secret, repr(prompt))
        self.assertFalse(any(hasattr(identity, name) for name in ('msa_token', 'device_token', 'user_token')))

    def test_connected_storage_can_be_sent_only_to_the_fixed_host(self):
        signer = XboxRequestSigner()
        signature = signer.sign_request(method='GET',
            url='https://titlestorage.xboxlive.com/connectedstorage/users/xuid(1000)/scids/test', body=b'')
        self.assertEqual(len(base64.b64decode(signature)), 76)
        calls = []
        transport = Transport(None, retries=0, direct=lambda *args: calls.append(args) or Response(200, {}, b'{}'))
        url = 'https://titlestorage.xboxlive.com/connectedstorage/users/xuid(1000)/scids/test'
        transport.request('GET', url, stage='hosted-test', headers={
            'Authorization': 'XBL3.0 x=user-hash;xsts-secret', 'Signature': signature,
        })
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0:2], ('GET', url))
        self.assertEqual(calls[0][2]['Signature'], signature)
        with self.assertRaises(ToolError):
            transport.request('GET', 'https://example.invalid/connectedstorage/test', stage='refused')
        self.assertEqual(len(calls), 1)


class HostedBackupAndSignOut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.old_data = app.DATA
        self.old_hosted = app.HOSTED_MODE
        app.DATA = self.data
        app.HOSTED_MODE = True
        self.controller = Controller(app)
        self.controller.storage = MemoryStorage()

    def tearDown(self):
        self.controller.close()
        app.DATA = self.old_data
        app.HOSTED_MODE = self.old_hosted
        self.tmp.cleanup()

    def test_backup_zip_contains_verified_original_cloud_files_only(self):
        self.controller.download()
        manifest = self.controller.batch / 'backup.json'
        verified = __import__('xbox_cloud.backup', fromlist=['verify']).verify(self.controller.batch)
        untrusted = self.controller.batch / 'workspace-secret.txt'
        untrusted.write_text('edited workspace; must not be in raw backup', encoding='utf-8')
        payload, name = self.controller.download_archive()
        self.assertTrue(name.startswith('gta-vi-cloud-backup-'))
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            self.assertEqual(set(archive.namelist()), {'backup.json', *verified['files'].keys()})
            self.assertEqual(archive.read('backup.json'), manifest.read_bytes())
            for relative in verified['files']:
                self.assertEqual(archive.read(relative), (self.controller.batch / relative).read_bytes())
            self.assertNotIn('workspace-secret.txt', archive.namelist())

    def test_sign_out_removes_temp_save_editor_and_auth_state(self):
        editor = self.data / 'editor-session'
        editor.mkdir()
        (editor / 'edit.jsav').write_bytes(b'private save edits')
        self.controller.root.mkdir(parents=True)
        (self.controller.root / 'temporary-token-file').write_text('test', encoding='utf-8')
        self.controller.editor = {'session': str(editor)}
        self.controller.identity = {'xuid': '1000', 'gamertag': 'Tester'}
        self.controller.target = {'xuid': '1000'}
        self.controller._identity = object()
        self.controller._pending = object()
        self.controller._pending_login = object()
        self.controller.signin = {'status': 'waiting'}
        self.controller.sign_out_and_clear()
        self.assertFalse(editor.exists())
        self.assertFalse(self.controller.root.exists())
        self.assertIsNone(self.controller.identity)
        self.assertIsNone(self.controller.target)
        self.assertIsNone(self.controller._identity)
        self.assertIsNone(self.controller._pending)
        self.assertIsNone(self.controller._pending_login)
        self.assertIsNone(self.controller.signin)


if __name__ == '__main__':
    unittest.main()
