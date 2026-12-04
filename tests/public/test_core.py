import os
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

from driftkings_gameface import ClientInfo, Framework, compatibility, injector


class NaHangarCompatibilityTests(unittest.TestCase):
    # Capability-based: the NA hangar capability needs only its native APIs. No opt-in flag,
    # no version match. (Replaces the earlier opt-in and version-prefix assertions.)
    APIs = (compatibility.API_USER_MISSION_PLUGINS,
            compatibility.API_WULF_VIEW, compatibility.API_RESOURCE_TREE)
    VERSION = 'v.2.4.2.0 #1010'

    def test_na_hangar_enabled_by_native_apis_without_opt_in(self):
        client = ClientInfo('NA', self.VERSION, self.APIs)
        capability = compatibility.CAP_HANGAR_PLUGIN
        self.assertTrue(compatibility.CompatibilityLayer().evaluate(capability, client).enabled)
        self.assertTrue(compatibility.CompatibilityLayer(allow_unvalidated=True).evaluate(capability, client).enabled)

    def test_na_hangar_requires_reported_apis_not_version(self):
        layer = compatibility.CompatibilityLayer()
        capability = compatibility.CAP_HANGAR_PLUGIN
        for missing in self.APIs:
            client = ClientInfo('NA', self.VERSION, set(self.APIs) - {missing})
            self.assertEqual(layer.evaluate(capability, client).reasons,
                             (compatibility.REASON_API_MISSING + ':' + missing,))
        for version in ('2.4.2', '2.4.2.1', None):
            client = ClientInfo('NA', version, self.APIs)
            self.assertTrue(layer.evaluate(capability, client).enabled)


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
