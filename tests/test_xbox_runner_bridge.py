"""No-data GitHub runner dispatch tests; do not contact Microsoft/Xbox."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from xbox_cloud import runner_bridge
from xbox_cloud.common import ToolError


class Response:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def post(self, url, **kwargs):
        self.kwargs = {'url': url, **kwargs}
        return self.response


class RunnerBridgeTests(unittest.TestCase):
    def test_dispatch_sends_only_fixed_workflow_ref(self):
        client = FakeClient(Response(200, {'workflow_run_id': 48192030088}))
        result = runner_bridge.dispatch_preflight('secret-token', client=client)

        self.assertEqual(client.kwargs['url'], runner_bridge.DISPATCH_URL)
        self.assertEqual(client.kwargs['json'], {'ref': runner_bridge.REF})
        self.assertIn('Bearer secret-token', client.kwargs['headers']['Authorization'])
        self.assertEqual(result['status'], 'dispatched')
        self.assertEqual(result['runUrl'], 'https://github.com/open-n-create/savegarage-gta6-personal/actions/runs/48192030088')
        self.assertNotIn('secret-token', str(result))

    def test_missing_token_fails_before_network_request(self):
        with patch.dict('os.environ', {'GITHUB_ACTIONS_TOKEN': ''}):
            with self.assertRaises(ToolError):
                runner_bridge.dispatch_preflight(None, client=FakeClient(Response(204)))

    def test_denied_response_does_not_return_github_body(self):
        client = FakeClient(Response(403, {'message': 'private diagnostic'}))
        with self.assertRaises(ToolError) as caught:
            runner_bridge.dispatch_preflight('secret-token', client=client)
        self.assertNotIn('private diagnostic', str(caught.exception))
        self.assertNotIn('secret-token', str(caught.exception))

    def test_empty_success_response_returns_workflow_page(self):
        result = runner_bridge.dispatch_preflight('secret-token', client=FakeClient(Response(204)))
        self.assertEqual(result['runUrl'], runner_bridge.WORKFLOW_URL)


if __name__ == '__main__':
    unittest.main()
