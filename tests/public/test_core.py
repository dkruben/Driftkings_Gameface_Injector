import os
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

from driftkings_gameface import ClientInfo, Framework, compatibility, injector


class FailingPreflight(injector.Backend):
    def is_supported(self):
        raise RuntimeError('preflight unavailable')


class ActivationTests(unittest.TestCase):
    def test_preflight_failure_returns_failed_without_initializing(self):
        client = ClientInfo('EU', '2.4.1', (
            compatibility.API_WULF_VIEW,
            compatibility.API_WULF_WINDOW,
            compatibility.API_RESOURCE_TREE,
        ))
        framework = Framework(client, allow_unvalidated=True,
                              backends={'own_window': FailingPreflight()})
        framework.register_view('Runtime', 'net.driftkings', 'hangar', 'mods/dgi/runtime')

        result = framework.activate('Runtime', 'hangar')

        self.assertEqual(result.status, injector.FAILED)
        self.assertIn('preflight unavailable', result.reason)
        self.assertIsNone(framework.get_status('Runtime'))
