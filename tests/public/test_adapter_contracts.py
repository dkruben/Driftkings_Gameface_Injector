# -*- coding: utf-8 -*-
"""Source-level contracts of the tracked adapters (no client, no native calls).

They cover gaps left by the legacy diagnostic suites for the current production path: the native probe must report
every API a production capability requires, and no activation gate on realm, version or build may exist.
"""
import io
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PYTHON_SRC = os.path.join(ROOT, 'src', 'python', 'driftkings_gameface')
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

from driftkings_gameface import compatibility  # noqa: E402

PRODUCTION_CAPABILITIES = (compatibility.CAP_OWN_WINDOW, compatibility.CAP_JS_BRIDGE, compatibility.CAP_HANGAR_PLUGIN)


def read(*parts):
    with io.open(os.path.join(PYTHON_SRC, *parts), encoding='utf-8') as handle:
        return handle.read()


class AdapterContracts(unittest.TestCase):
    def test_the_native_probe_reports_every_api_a_production_capability_requires(self):
        probed = set(re.findall(r'cp\.(API_[A-Z_]+)', read('adapters', 'natives.py')))
        for capability in PRODUCTION_CAPABILITIES:
            for api in compatibility.CAPABILITY_REQUIREMENTS[capability]:
                names = [name for name in dir(compatibility) if name.startswith('API_') and getattr(compatibility, name) == api]
                self.assertTrue(set(names) & probed, '%s requires %s but natives.probe_apis never probes it' % (capability, api))

    def test_the_unimplemented_results_transport_was_removed(self):
        self.assertNotIn('results_plugin', read('registry.py') + read('compatibility.py') + read('injector.py'))
        self.assertFalse(hasattr(compatibility, 'CAP_RESULTS_PLUGIN'))
        self.assertFalse(hasattr(compatibility, 'API_RESULTS_PLUGIN_PATHS'))

    def test_no_realm_version_or_build_gate_exists_in_the_sources(self):
        for removed in ('SUPPORTED_REALMS', 'UNSUPPORTED_REALMS', 'DEFAULT_RULES', 'CapabilityRule'):
            self.assertFalse(hasattr(compatibility, removed), removed)
        for folder, _dirs, names in os.walk(PYTHON_SRC):
            for name in names:
                if name.endswith('.py') and name != 'compatibility.py':
                    text = read(os.path.relpath(os.path.join(folder, name), PYTHON_SRC))
                    self.assertIsNone(re.search(r'CURRENT_REALM\s*(==|!=|in)\s', text), name)

    def test_every_adapter_source_is_present_and_project_owned(self):
        adapters = sorted(name for name in os.listdir(os.path.join(PYTHON_SRC, 'adapters')) if name.endswith('.py'))
        self.assertEqual(adapters, ['__init__.py', 'battle_window.py', 'hangar_plugin.py', 'hangar_requests.py', 'instance.py', 'native_resources.py', 'natives.py', 'wulf_model.py'])
        for name in adapters:
            text = read('adapters', name)
            self.assertNotIn('Wargaming.net', text, name)
            self.assertIsNone(re.search(r'[A-Za-z]:\\\\?Users\\\\', text), name)


if __name__ == '__main__':
    unittest.main()
