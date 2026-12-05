# -*- coding: utf-8 -*-
"""Regression contract of the DGI surface used by the frozen reference consumer (SessionStats, accepted HEAD
dc54fecf148e941166a76721e340ff4add602484, candidate 0.1.0-alpha.13-wnx.2).

The names, parameters and values below were transcribed from that consumer's ``dgi_contract.py`` and ``dgi_ui.py``;
this test has no dependency on the consumer's repository. It drives the real DGI modules with simulated natives,
so it proves the Python contract and NOT behaviour inside a real client.
"""
import inspect
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

import driftkings_gameface  # noqa: E402
from driftkings_gameface import Framework, bridge, build_info, compatibility, injector  # noqa: E402
from driftkings_gameface.adapters import hangar_plugin, natives, wulf_model  # noqa: E402

# Consumer constants (dgi_ui.py).
VIEW = 'DriftkingsSessionStats'
OWNER = 'driftkings.sessionstats'
COMPONENT = 'driftkings_sessionstats'
RESOURCE = 'mods/driftkings_sessionstats/hangar'
URL = 'coui://gui/gameface/mods/driftkings_sessionstats/hangar.js'
RESOURCE_ID = 73192
MEMBERS = (
    ('driftkings_gameface', 'Framework', ('activate', 'register_view', 'shutdown')),
    ('driftkings_gameface.adapters.hangar_plugin', 'HangarPluginBackend', ()),
    ('driftkings_gameface.adapters.natives', 'detect_client_info', ()),
    ('driftkings_gameface.bridge', 'BridgeChannel', ('publish', 'register_command', 'attach', 'sequence')),
    ('driftkings_gameface.bridge', 'ViewSink', ('send',)),
    ('driftkings_gameface.adapters.wulf_model', 'WulfModelSink', ('send', 'send_ack')),
)
PARAMETERS = (
    ('driftkings_gameface', 'Framework', None, ('client', 'backends')),
    ('driftkings_gameface', 'Framework', 'register_view', ('name', 'owner', 'context', 'resource', 'transport')),
    ('driftkings_gameface', 'Framework', 'activate', ('name', 'context')),
    ('driftkings_gameface.adapters.hangar_plugin', 'HangarPluginBackend', None,
     ('component', 'plugin_url', 'configure', 'interactive')),
    ('driftkings_gameface.bridge', 'BridgeChannel', 'register_command', ('name', 'handler', 'arg_type', 'required')),
)

_argspec = getattr(inspect, 'getfullargspec', None) or inspect.getargspec


class Event(list):
    def __iadd__(self, callback):
        self.append(callback)
        return self

    def __isub__(self, callback):
        self.remove(callback)
        return self

    def fire(self, *args):
        for callback in list(self):
            callback(*args)


class Model(object):
    """Minimal ``frameworks.wulf.ViewModel``."""

    def __init__(self, properties, commands):
        self.values = []
        self._initialize()

    def _initialize(self):
        pass

    def _addStringProperty(self, name, value):
        self.values.append(value)

    def _addCommand(self, name):
        return Event()

    def _setString(self, index, value):
        self.values[index] = value

    def transaction(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class ViewComponent(object):
    def __init__(self, layoutID=None, model=None, **kwargs):
        self._model = model()

    def getViewModel(self):
        return self._model

    def _onLoaded(self, *args, **kwargs):
        pass

    def _finalize(self):
        pass


class IUserMissionPlugin(object):
    pass


def fake_natives(registered):
    tree = natives.Natives(mods=natives.Natives(driftkings_sessionstats=natives.Natives(hangar=lambda: RESOURCE_ID)),
                           aliases=natives.Natives(common=natives.Natives(none=lambda: 1)))
    return natives.Natives(ViewModel=Model, R=tree, ViewComponent=ViewComponent, IUserMissionPlugin=IUserMissionPlugin,
                           registerUserMissionPlugins=registered.extend)


def client(apis=(compatibility.API_USER_MISSION_PLUGINS, compatibility.API_WULF_VIEW, compatibility.API_RESOURCE_TREE)):
    return compatibility.ClientInfo('NA', '2.4.2.0', apis)


class SurfaceTests(unittest.TestCase):
    def test_every_symbol_and_parameter_the_consumer_checks_exists(self):
        for module_name, name, members in MEMBERS:
            module = __import__(module_name, fromlist=[name])
            target = getattr(module, name)
            for member in members:
                self.assertTrue(hasattr(target, member), '%s.%s' % (name, member))
        for module_name, name, method, parameters in PARAMETERS:
            module = __import__(module_name, fromlist=[name])
            target = getattr(module, name)
            function = target.__init__ if method is None else getattr(target, method)
            accepted = _argspec(function).args
            for parameter in parameters:
                self.assertIn(parameter, accepted, '%s.%s(%s)' % (name, method, parameter))

    def test_status_constant_build_label_and_optional_framework_arguments(self):
        self.assertEqual(injector.ACTIVE, 'ACTIVE')
        self.assertTrue(hasattr(build_info, 'BUILD_VERSION'))           # diagnostic only; any value is accepted
        accepted = _argspec(Framework.__init__).args
        self.assertNotIn('allow_unvalidated', accepted)                 # the consumer passes it only if accepted
        self.assertEqual(driftkings_gameface.__version__, '0.1.0')

    def test_modules_the_consumer_tests_import_remain_importable(self):
        for module in ('bridge', 'build_info', 'compatibility', 'diagnostics', 'injector'):
            __import__('driftkings_gameface.' + module)
        for module in ('hangar_requests', 'natives', 'hangar_plugin', 'wulf_model'):
            __import__('driftkings_gameface.adapters.' + module)
        self.assertTrue(hasattr(natives, 'Natives') and hasattr(natives, 'load_hangar'))
        self.assertTrue(hasattr(compatibility, 'ClientInfo'))
        for api in ('API_USER_MISSION_PLUGINS', 'API_WULF_VIEW', 'API_RESOURCE_TREE'):
            self.assertTrue(hasattr(compatibility, api))
        self.assertTrue(hasattr(bridge.ViewSink, 'is_available'))


class HangarFlowTests(unittest.TestCase):
    def setUp(self):
        hangar_plugin._plugin_classes.clear()      # the class registry lives for the process, as in the client
        self.addCleanup(hangar_plugin._plugin_classes.clear)
        self.registered = []
        self.disposed = []
        self.channels = {}
        self.calls = []

    def configure(self, channel, sink):
        instance = channel.instance_id
        self.channels[instance] = (channel, sink)

        def on_ready():
            sink.send_ack(json.dumps({'v': 1, 'ack': 'onReady', 'component': COMPONENT, 'instance_id': instance}))

        def echo(args):
            self.calls.append(args)
            return args

        def refuse(args):
            return {'ok': False, 'error': 'history_unavailable'}

        channel.register_command('onReady', on_ready)
        channel.register_command('request_echo', echo, 'object', required=True)
        channel.register_command('request_refuse', refuse, 'object', required=True)
        channel.publish('sessionstats.invalidate', {'instance_id': instance, 'revision': '1', 'account_available': True})
        return lambda: self.disposed.append(instance)

    def start(self, backend_natives=None):
        backend = hangar_plugin.HangarPluginBackend(COMPONENT, URL, self.configure, natives=backend_natives or fake_natives(self.registered), interactive=True)
        framework = Framework(client(), backends={'hangar_plugin': backend})
        framework.register_view(VIEW, OWNER, 'hangar', RESOURCE, transport='hangar_plugin')
        return framework, backend, framework.activate(VIEW, 'hangar')

    def request(self, model, instance, operation, args, request_id='r1'):
        payload = {'request_id': request_id, 'instance_id': instance, 'operation': operation, 'args': args}
        model.onRequest.fire({'request': json.dumps(payload)})
        text = model.values[1]
        data = json.loads(text)['data']
        return text, data

    def test_registration_activation_resource_and_plugin_contract(self):
        framework, backend, result = self.start()
        self.assertEqual(result.status, 'ACTIVE')
        self.assertEqual(len(self.registered), 1)
        plugin = self.registered[0]
        self.assertTrue(plugin.isPluginEnabled())
        self.assertEqual(plugin.getPathToResource(), URL)
        self.assertEqual(plugin.getViewAlias(), RESOURCE_ID)
        self.assertEqual(plugin.getDependencies(), [])
        self.assertEqual(framework.get_status(VIEW), 'ACTIVE')
        self.assertEqual(framework.activate(VIEW, 'hangar').status, 'ALREADY_ACTIVE')
        framework.shutdown()
        self.assertFalse(plugin.isPluginEnabled())

    def test_instance_identity_bridge_requests_responses_and_disposal(self):
        framework, backend, _ = self.start()
        presenter = self.registered[0]()
        presenter._onLoaded()
        self.assertEqual(backend.live_instances(), 1)
        (instance, (channel, sink)), = list(self.channels.items())
        self.assertTrue(re.match(r'^hangar#\d+$', instance))
        self.assertEqual(channel.instance_id, instance)
        model = presenter.getViewModel()
        self.assertEqual(model.values[0], COMPONENT)                       # `component` marker the JS side matches
        envelope = json.loads(model.values[1])
        self.assertEqual((envelope['v'], envelope['type']), (1, 'sessionstats.invalidate'))
        self.assertEqual(channel.sequence, 1)
        # onReady -> ack property (written through the sink, as the consumer does)
        model.onReady.fire()
        ack = json.loads(model.values[2])
        self.assertEqual((ack['ack'], ack['component'], ack['instance_id']), ('onReady', COMPONENT, instance))
        # request -> hangar.response with the exact wire shape the consumer's size computation assumes
        text, data = self.request(model, instance, 'echo', {'n': 1})
        self.assertEqual(data, {'request_id': 'r1', 'instance_id': instance, 'owner': OWNER, 'ok': True, 'value': {'n': 1}})
        body = json.dumps(data, sort_keys=True, separators=(',', ':'))
        self.assertEqual(text, '{"v":1,"seq":%d,"type":"hangar.response","data":%s}' % (channel.sequence, body))
        # a handler returning its own error map is carried as the value (the consumer accepts this form)
        _, data = self.request(model, instance, 'refuse', {}, 'r2')
        self.assertEqual((data['ok'], data['value']), (True, {'ok': False, 'error': 'history_unavailable'}))
        # protocol errors
        self.assertEqual(self.request(model, 'hangar#999999', 'echo', {}, 'r3')[1]['error'], 'stale_instance')
        self.assertEqual(self.request(model, instance, 'unknown', {}, 'r4')[1]['error'], 'unknown_command')
        self.assertEqual(self.request(model, instance, 'echo', {}, 'bad id')[1]['error'], 'invalid_request_id')
        self.assertEqual(self.request(model, instance, 'echo', [], 'r5')[1]['error'], 'invalid_request')
        model.onRequest.fire({'request': '{'})
        self.assertEqual(json.loads(model.values[1])['data']['error'], 'invalid_json')
        # finalization disposes the consumer's disposer once, closes the channel and silences late callbacks
        sequence = channel.sequence
        presenter._finalize()
        presenter._finalize()
        self.assertEqual(self.disposed, [instance])
        self.assertEqual(backend.live_instances(), 0)
        self.assertEqual(channel.state, bridge.CLOSED)
        before = model.values[1]
        model.onRequest.fire({'request': json.dumps({'request_id': 'late', 'instance_id': instance, 'operation': 'echo', 'args': {}})})
        self.assertEqual(model.values[1], before)
        self.assertEqual(channel.sequence, sequence)
        with self.assertRaises(wulf_model.SinkDisposedError):
            sink.send_ack('late')

    def test_oversized_response_is_replaced_by_a_bounded_error(self):
        framework, backend, _ = self.start()
        presenter = self.registered[0]()
        presenter._onLoaded()
        (instance, (channel, sink)), = list(self.channels.items())
        channel.register_command('request_large', lambda args: 'x' * 70000, 'object', required=True)
        _, data = self.request(presenter.getViewModel(), instance, 'large', {})
        self.assertEqual((data['ok'], data['error']), (False, 'invalid_response'))

    def test_two_instances_do_not_cross(self):
        framework, backend, _ = self.start()
        first, second = self.registered[0](), self.registered[0]()
        first._onLoaded()
        second._onLoaded()
        ids = sorted(self.channels)
        self.assertEqual(len(ids), 2)
        a, b = first.getViewModel(), second.getViewModel()
        # each model answers only requests addressed to its own instance
        self.assertEqual(self.request(a, ids[1], 'echo', {}, 'x')[1]['error'], 'stale_instance')
        self.assertEqual(self.request(b, ids[0], 'echo', {}, 'y')[1]['error'], 'stale_instance')
        first._finalize()
        self.assertEqual(backend.live_instances(), 1)
        self.assertEqual(self.request(b, ids[1], 'echo', {'ok': 1}, 'z')[1]['ok'], True)
        framework.shutdown()
        self.assertEqual(backend.live_instances(), 0)

    def test_consumer_monkeypatched_loaders_path(self):
        """The consumer's own tests patch ``natives.load_hangar``/``detect_client_info`` instead of passing natives."""
        native = fake_natives(self.registered)
        detect, load = natives.detect_client_info, natives.load_hangar
        try:
            natives.detect_client_info = lambda: client()
            natives.load_hangar = lambda: native
            backend = hangar_plugin.HangarPluginBackend(COMPONENT, URL, self.configure, interactive=True)
            framework = Framework(natives.detect_client_info(), backends={'hangar_plugin': backend})
            framework.register_view(VIEW, OWNER, 'hangar', RESOURCE, transport='hangar_plugin')
            self.assertEqual(framework.activate(VIEW, 'hangar').status, injector.ACTIVE)
        finally:
            natives.detect_client_info, natives.load_hangar = detect, load
        framework.shutdown()
        self.assertFalse(self.registered[0].isPluginEnabled())

    def test_unavailable_natives_and_missing_capability_fail_closed(self):
        def missing():
            raise ImportError('gui.shared.system_factory')
        detect, load = natives.detect_client_info, natives.load_hangar
        try:
            natives.load_hangar = missing
            backend = hangar_plugin.HangarPluginBackend(COMPONENT, URL, self.configure, interactive=True)
            framework = Framework(client(), backends={'hangar_plugin': backend})
            framework.register_view(VIEW, OWNER, 'hangar', RESOURCE, transport='hangar_plugin')
            result = framework.activate(VIEW, 'hangar')
            self.assertEqual(result.status, injector.UNSUPPORTED)
            self.assertNotEqual(result.status, 'ACTIVE')
        finally:
            natives.load_hangar = load
        backend = hangar_plugin.HangarPluginBackend(COMPONENT, URL, self.configure, natives=fake_natives(self.registered), interactive=True)
        refused = Framework(client(()), backends={'hangar_plugin': backend})
        refused.register_view(VIEW, OWNER, 'hangar', RESOURCE, transport='hangar_plugin')
        self.assertEqual(refused.activate(VIEW, 'hangar').status, injector.REFUSED)
        self.assertEqual(self.registered, [])                              # nothing was registered with the client

    def test_resource_alias_collision_between_owners_is_refused(self):
        framework, backend, _ = self.start()
        other = hangar_plugin.HangarPluginBackend(COMPONENT, URL, self.configure, natives=fake_natives(self.registered), interactive=True)
        second = Framework(client(), backends={'hangar_plugin': other})
        second.register_view('Other', 'someone.else', 'hangar', RESOURCE, transport='hangar_plugin')
        self.assertEqual(second.activate('Other', 'hangar').status, injector.FAILED)
        framework.shutdown()


if __name__ == '__main__':
    unittest.main()
