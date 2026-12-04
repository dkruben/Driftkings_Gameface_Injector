"""Targeted request tests using a minimal WULF command event and model."""
import json
import unittest

from driftkings_gameface import bridge, injector
from driftkings_gameface.adapters import hangar_plugin, natives
from driftkings_gameface.adapters.instance import InstanceRuntime
from driftkings_gameface.adapters.wulf_model import payload_model_class


class Event(list):
    def notify(self, value=None):
        for callback in list(self):
            if value is None:
                callback()
            else:
                callback(value)

    def from_gameface(self, value):
        # NA discards a non-map argument and still invokes the command.
        self.notify(value if isinstance(value, dict) else None)

    def __iadd__(self, callback):
        self.append(callback)
        return self

    def __isub__(self, callback):
        self.remove(callback)
        return self


class Model(object):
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


class RequestTests(unittest.TestCase):
    def create_view(self, owner):
        def fail(args):
            raise ValueError('private detail')

        def configure(channel, sink):
            channel.register_command('onReady', lambda: sink.send_ack('ready'))
            channel.register_command('request_echo', lambda data: data, 'object',
                                     validator=lambda data: 'text' in data)
            channel.register_command('request_large', lambda data: 'x' * 65536, 'object')
            channel.register_command('request_fail', fail, 'object')
            channel.register_command('request_validator', lambda data: None, 'object', validator=fail)

        model = payload_model_class(Model, owner, ('onRequest',))()
        runtime = InstanceRuntime('hangar', owner, model, configure, request_owner=owner)
        runtime.attach()
        return runtime, model

    def test_round_trip_and_disposal(self):
        first, model = self.create_view('example.first')
        second, other = self.create_view('example.second')
        ids = iter(range(30))

        def send(operation, args, instance=None, owner=None):
            request_id = str(next(ids))
            request = dict(request_id=request_id, instance_id=instance or first.instance_id,
                           operation=operation, args=args)
            if owner is not None:
                request['owner'] = owner
            model.onRequest.from_gameface({'request': json.dumps(request)})
            data = json.loads(model.values[1])['data']
            self.assertEqual(data['request_id'], request_id)
            self.assertEqual(data['instance_id'], first.instance_id)
            self.assertEqual(data['owner'], 'example.first')
            return data

        model.onReady[0]()
        self.assertEqual(model.values[2], 'ready')
        data = {'text': u'\u00e9', 'arena': '2316573260949282929', 'nested': {'values': [True, 42, None]}}
        self.assertEqual(send('echo', data)['value'], data)
        self.assertEqual(send('echo', {}, owner='example.second')['error'], 'invalid_request')
        self.assertEqual(send('echo', [], None)['error'], 'invalid_request')
        self.assertEqual(send('echo', {})['error'], 'argument_rejected')
        self.assertEqual(send('onReady', {})['error'], 'unknown_command')
        self.assertEqual(send('echo', data, second.instance_id)['error'], 'stale_instance')
        self.assertEqual(send('large', {})['error'], 'invalid_response')
        self.assertEqual(send('fail', {})['error'], 'handler_error')
        self.assertEqual(send('validator', {})['error'], 'handler_error')
        self.assertEqual(other.values[1], '{}')
        model.onRequest.from_gameface({'request': u'\u00e9' * 32769})
        self.assertEqual(json.loads(model.values[1])['data']['error'], 'request_too_large')
        model.onRequest.from_gameface({'request': '{'})
        self.assertEqual(json.loads(model.values[1])['data']['error'], 'invalid_json')
        model.onRequest.from_gameface({'request': []})
        self.assertEqual(json.loads(model.values[1])['data']['error'], 'invalid_request_map')
        previous = model.values[1]
        model.onRequest.from_gameface('old naked string')
        self.assertEqual(model.values[1], previous)
        self.assertEqual(first.channel.handle_command('onRequest').reason, 'missing_argument')

        class NativeMapProxy(object):
            def get(self, name):
                return json.dumps(dict(request_id='proxy', instance_id=first.instance_id,
                                       operation='echo', args=data)) if name == 'request' else None

        model.onRequest.notify(NativeMapProxy())
        self.assertEqual(json.loads(model.values[1])['data']['value'], data)
        stale = model.onRequest[0]
        self.assertTrue(first.dispose())
        self.assertEqual(model.onRequest, [])
        self.assertEqual(model.onReady, [])
        payload = model.values[1]
        stale('{}')
        self.assertEqual(model.values[1], payload)
        self.assertEqual(first.channel.handle_command('onRequest', '{}').reason, 'closed')
        self.assertEqual(len(other.onRequest), 1)
        second.dispose()

    def test_opt_in_registration_and_alias_ownership(self):
        class Presenter(object):
            def __init__(self, layoutID, model):
                self.model = model()

            def getViewModel(self):
                return self.model

            def _onLoaded(self):
                pass

            def _finalize(self):
                pass

        class MissionPlugin(object):
            pass

        registered = []
        tree = natives.Natives(mods=natives.Natives(dgi=natives.Natives(ping=lambda: 99)),
                               aliases=natives.Natives(common=natives.Natives(none=lambda: 0)))
        native = natives.Natives(ViewModel=Model, R=tree, ViewComponent=Presenter,
                                 IUserMissionPlugin=MissionPlugin, registerUserMissionPlugins=registered.extend)
        backend = hangar_plugin.HangarPluginBackend('Ping', 'coui://ping', lambda channel, sink: None,
                                                     natives=native, interactive=True)
        spec = natives.Natives(owner='example.ping', resource='mods/dgi/ping')
        result = backend.load(spec)
        self.assertEqual(result.status, injector.BACKEND_OK)
        cls, = registered
        first = cls()
        first._onLoaded()
        first._onLoaded()
        self.assertEqual(len(first.model.onRequest), 1)
        self.assertEqual(len(first.model.onReady), 1)
        self.assertEqual(backend.load(natives.Natives(owner='other.plugin', resource=spec.resource)).status,
                         injector.BACKEND_FAILED)
        first._finalize()
        self.assertEqual(first.model.onRequest, [])
        second = cls()
        second._onLoaded()
        self.assertEqual(len(second.model.onRequest), 1)
        result.disposer()
        self.assertEqual(second.model.onRequest, [])
        self.assertEqual(registered, [cls])

    def test_exact_full_envelope_limit_and_sequence_growth(self):
        channel = bridge.BridgeChannel('test', max_payload_bytes=40)
        sample = channel._envelope('t', '""')
        text = 'x' * (40 - len(sample))

        class Sink(bridge.ViewSink):
            def is_available(self):
                return True

            def send(self, value):
                self.value = value

        sink = Sink()
        channel.attach(sink)
        channel.mark_js_ready()
        self.assertEqual(channel.publish('t', text + 'x'), bridge.REJECTED)
        self.assertEqual(channel.publish('t', text), bridge.PUBLISHED)
        self.assertEqual(len(sink.value.encode('utf-8')), 40)
        channel.detach()
        channel._seq = 8
        self.assertEqual(channel.publish('a', text), bridge.BUFFERED)
        self.assertEqual(channel.publish('b', text), bridge.BUFFERED)
        channel.attach(sink)
        channel.mark_js_ready()
        self.assertEqual(json.loads(sink.value)['type'], 'a')
        self.assertEqual(channel.sequence, 9)


if __name__ == '__main__':
    unittest.main()
