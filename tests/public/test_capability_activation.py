# -*- coding: utf-8 -*-
"""Capability-based activation regression tests (public, synthetic, no native calls)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

from driftkings_gameface import ClientInfo, Framework, compatibility, injector  # noqa: E402
from driftkings_gameface import bridge as bridge_module  # noqa: E402
from driftkings_gameface import registry as registry_module  # noqa: E402

OWN_WINDOW_APIS = (compatibility.API_WULF_VIEW, compatibility.API_WULF_WINDOW, compatibility.API_RESOURCE_TREE)
HANGAR_APIS = (compatibility.API_USER_MISSION_PLUGINS, compatibility.API_WULF_VIEW, compatibility.API_RESOURCE_TREE)
ALL_APIS = tuple(set(OWN_WINDOW_APIS + HANGAR_APIS))


class RecordingBackend(injector.Backend):
    """Test double. Never touches the client; records each load call."""

    def __init__(self, transport, outcome=None, raise_on_load=None, disposer=None):
        self.transport = transport
        self.loads = 0
        self.disposed = 0
        self._outcome = outcome
        self._raise = raise_on_load
        self._disposer = disposer

    def is_supported(self):
        return True

    def load(self, spec):
        self.loads += 1
        if self._raise is not None:
            raise self._raise
        if self._outcome is not None:
            return self._outcome
        def dispose():
            self.disposed += 1
            return True
        return injector.BackendResult(injector.BACKEND_OK, 'test', disposer=self._disposer or dispose)


class CapabilityLayerTests(unittest.TestCase):
    def layer(self):
        return compatibility.CompatibilityLayer()

    def test_unknown_realm_version_and_build_with_compatible_apis_is_enabled(self):
        for realm, version in (('XX', 'v.9.9.9.9 #424242'), ('RU', 'build 7'), ('EU', None), ('NA', 'unparsed text')):
            client = ClientInfo(realm, version, ALL_APIS)
            for capability in compatibility.CAPABILITIES:
                self.assertTrue(self.layer().evaluate(capability, client).enabled, (realm, version, capability))

    def test_realm_and_version_do_not_change_the_decision(self):
        apis = OWN_WINDOW_APIS
        decisions = set(self.layer().evaluate(compatibility.CAP_OWN_WINDOW, ClientInfo(r, v, apis)).status
                        for r in ('EU', 'NA', 'ASIA', 'CN', 'CT', 'RU', 'KR') for v in ('2.4.1', '2.4.2.0', None))
        self.assertEqual(decisions, {compatibility.ENABLED})

    def test_missing_native_api_disables_only_the_dependent_capability(self):
        client = ClientInfo('NA', 'v.2.4.2.0 #1010', set(ALL_APIS) - {compatibility.API_USER_MISSION_PLUGINS})
        layer = self.layer()
        self.assertFalse(layer.evaluate(compatibility.CAP_HANGAR_PLUGIN, client).enabled)
        self.assertEqual(layer.evaluate(compatibility.CAP_HANGAR_PLUGIN, client).reasons,
                         (compatibility.REASON_API_MISSING + ':' + compatibility.API_USER_MISSION_PLUGINS,))
        self.assertTrue(layer.evaluate(compatibility.CAP_OWN_WINDOW, client).enabled)
        self.assertTrue(layer.evaluate(compatibility.CAP_JS_BRIDGE, client).enabled)

    def test_each_missing_required_api_is_reported(self):
        client = ClientInfo('EU', '2.4.1', ())
        decision = self.layer().evaluate(compatibility.CAP_HANGAR_PLUGIN, client)
        self.assertEqual(sorted(decision.reasons),
                         sorted(compatibility.REASON_API_MISSING + ':' + api for api in HANGAR_APIS))

    def test_partial_capability_with_only_some_apis_stays_disabled(self):
        client = ClientInfo('EU', '2.4.1', (compatibility.API_WULF_VIEW,))
        self.assertFalse(self.layer().evaluate(compatibility.CAP_OWN_WINDOW, client).enabled)
        self.assertTrue(self.layer().evaluate(compatibility.CAP_JS_BRIDGE, client).enabled)

    def test_unknown_capability_is_disabled(self):
        decision = self.layer().evaluate('not_a_capability', ClientInfo('EU', '2.4.1', ALL_APIS))
        self.assertEqual(decision.reasons, (compatibility.REASON_UNKNOWN_CAPABILITY,))

    def test_the_legacy_gate_arguments_and_names_were_removed(self):
        for kwargs in ({'allow_unvalidated': True}, {'rules': ()}):
            with self.assertRaises(TypeError):
                compatibility.CompatibilityLayer(**kwargs)
            with self.assertRaises(TypeError):
                Framework(ClientInfo('XX', None, ()), **kwargs)
        for removed in ('DEFAULT_RULES', 'SUPPORTED_REALMS', 'UNSUPPORTED_REALMS', 'CapabilityRule', 'CAP_RESULTS_PLUGIN'):
            self.assertFalse(hasattr(compatibility, removed), removed)
        self.assertNotIn('results', registry_module.CONTEXTS)
        self.assertNotIn('results_plugin', registry_module.TRANSPORTS)


class FrameworkActivationTests(unittest.TestCase):
    def framework(self, apis, backend):
        client = ClientInfo('XX', 'build 9.9.9', apis)
        fw = Framework(client, backends={'own_window': backend})
        fw.register_view('Panel', 'owner.a', 'hangar', 'mods/dgi/panel')
        return fw

    def test_unknown_realm_and_build_activates_with_compatible_natives(self):
        backend = RecordingBackend('own_window')
        fw = self.framework(OWN_WINDOW_APIS, backend)
        result = fw.activate('Panel', 'hangar')
        self.assertEqual(result.status, injector.ACTIVE)
        self.assertEqual(backend.loads, 1)

    def test_missing_natives_refuse_before_any_backend_load(self):
        backend = RecordingBackend('own_window')
        fw = self.framework((compatibility.API_WULF_VIEW,), backend)
        result = fw.activate('Panel', 'hangar')
        self.assertEqual(result.status, injector.REFUSED)
        self.assertEqual(backend.loads, 0)
        self.assertIsNone(fw.get_status('Panel'))

    def test_failed_load_is_contained_and_leaves_nothing_active(self):
        backend = RecordingBackend('own_window', raise_on_load=RuntimeError('native failure'))
        fw = self.framework(OWN_WINDOW_APIS, backend)
        result = fw.activate('Panel', 'hangar')
        self.assertEqual(result.status, injector.FAILED)
        self.assertIn('native failure', result.reason)
        self.assertNotEqual(fw.get_status('Panel'), 'ACTIVE')

    def test_backend_refusal_is_reported_without_activation(self):
        backend = RecordingBackend('own_window', outcome=injector.BackendResult(injector.BACKEND_FAILED, 'init refused'))
        fw = self.framework(OWN_WINDOW_APIS, backend)
        result = fw.activate('Panel', 'hangar')
        self.assertEqual(result.status, injector.FAILED)
        self.assertEqual(result.reason, 'init refused')

    def test_clean_disposal_runs_disposer_once(self):
        backend = RecordingBackend('own_window')
        fw = self.framework(OWN_WINDOW_APIS, backend)
        fw.activate('Panel', 'hangar')
        first = fw.injector.deactivate('Panel')
        second = fw.injector.deactivate('Panel')
        self.assertEqual(first.status, injector.INACTIVE)
        self.assertEqual(second.status, injector.INACTIVE)
        self.assertEqual(backend.disposed, 1)

    def test_wrong_context_and_duplicate_activation_are_contained(self):
        backend = RecordingBackend('own_window')
        fw = self.framework(OWN_WINDOW_APIS, backend)
        self.assertEqual(fw.activate('Panel', 'battle').status, injector.INVALID)
        self.assertEqual(fw.activate('Panel', 'hangar').status, injector.ACTIVE)
        self.assertEqual(fw.activate('Panel', 'hangar').status, injector.ALREADY_ACTIVE)
        self.assertEqual(backend.loads, 1)

    def test_owner_isolation_blocks_foreign_removal(self):
        backend = RecordingBackend('own_window')
        fw = self.framework(OWN_WINDOW_APIS, backend)
        with self.assertRaises(registry_module.OwnershipError):
            fw.remove_view('Panel', 'owner.b')
        self.assertIn('Panel', fw.registry)

    def test_multiple_consumers_are_independent(self):
        backend = RecordingBackend('own_window')
        fw = self.framework(OWN_WINDOW_APIS, backend)
        fw.register_view('Other', 'owner.b', 'hangar', 'mods/dgi/other')
        self.assertEqual(fw.activate('Panel', 'hangar').status, injector.ACTIVE)
        self.assertEqual(fw.activate('Other', 'hangar').status, injector.ACTIVE)
        self.assertEqual(fw.remove_view('Panel', 'owner.a').status, injector.INACTIVE)
        self.assertEqual(fw.get_status('Other'), 'ACTIVE')

    def test_failed_removal_keeps_the_view_and_the_bridge_so_it_can_be_retried(self):
        state = {'fail': True}

        def dispose():
            if state['fail']:
                raise RuntimeError('native cleanup failed')
        backend = RecordingBackend('own_window', disposer=dispose)
        fw = self.framework(OWN_WINDOW_APIS, backend)
        fw.activate('Panel', 'hangar')
        channel = fw.bridge_for('Panel')
        self.assertEqual(fw.remove_view('Panel', 'owner.a').status, injector.FAILED)
        self.assertIn('Panel', fw.registry)
        self.assertIs(fw.bridge_for('Panel'), channel)
        self.assertNotEqual(channel.state, bridge_module.CLOSED)
        state['fail'] = False
        self.assertEqual(fw.remove_view('Panel', 'owner.a').status, injector.INACTIVE)
        self.assertNotIn('Panel', fw.registry)
        self.assertEqual(channel.state, bridge_module.CLOSED)


class PartialRollbackTests(unittest.TestCase):
    def test_second_step_failure_rolls_back_first_step_and_marks_failed(self):
        from driftkings_gameface import lifecycle
        disposed = []
        item = lifecycle.ComponentLifecycle('Panel', 'owner.a', 'hangar')

        def first():
            return lambda: disposed.append('first')

        def second():
            raise RuntimeError('native init failed')

        with self.assertRaises(RuntimeError):
            item.initialize([first, second])
        self.assertEqual(disposed, ['first'])
        self.assertEqual(item.state, lifecycle.FAILED)
        self.assertTrue(item.dispose())


class BidirectionalTransportTests(unittest.TestCase):
    class Sink(bridge_module.ViewSink):
        def __init__(self):
            self.sent = []

        def is_available(self):
            return True

        def send(self, text):
            self.sent.append(text)
            return True

    def test_python_to_js_publish_after_ready_and_js_to_python_command(self):
        fw = Framework(ClientInfo('XX', 'build 1', ALL_APIS), backends={})
        fw.register_view('Panel', 'owner.a', 'hangar', 'mods/dgi/panel')
        channel = fw.bridge_for('Panel')
        seen = []
        channel.register_command('ping', lambda arg: seen.append(arg) or 'pong', arg_type='string')
        sink = self.Sink()
        channel.attach(sink)
        channel.mark_js_ready()
        self.assertEqual(channel.publish('state', {'x': 1}), bridge_module.PUBLISHED)
        self.assertTrue(sink.sent and '"type":"state"' in sink.sent[-1])
        result = channel.handle_command('ping', 'hello')
        self.assertTrue(result.ok)
        self.assertEqual(seen, ['hello'])

    def test_unknown_command_is_rejected_without_raising(self):
        fw = Framework(ClientInfo('XX', 'build 1', ALL_APIS), backends={})
        fw.register_view('Panel', 'owner.a', 'hangar', 'mods/dgi/panel')
        result = fw.bridge_for('Panel').handle_command('missing')
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'unknown_command')


if __name__ == '__main__':
    unittest.main()
