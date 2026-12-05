# -*- coding: utf-8 -*-
"""The two educational examples (examples/hangar, examples/battle) driven through the real DGI modules with
simulated natives. This proves the examples use the public API correctly and clean up after themselves; it does
NOT prove anything about a real client (runtime validation of both examples is pending, Stage 4)."""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_battle_window as battle_env  # noqa: E402  (simulated Battle natives)
import test_consumer_contract as hangar_env  # noqa: E402  (simulated Hangar natives)
from driftkings_gameface import compatibility, injector  # noqa: E402
from driftkings_gameface.adapters import hangar_plugin, natives  # noqa: E402


BATTLE_CLIENT = compatibility.ClientInfo('XX', None, (compatibility.API_WULF_VIEW, compatibility.API_WULF_WINDOW,
                                                      compatibility.API_RESOURCE_TREE))


def load_example(name):
    path = os.path.join(ROOT, 'examples', name, 'python', 'mod_dgi_example_%s.py' % name)
    if sys.version_info[0] >= 3:
        import importlib.util
        spec = importlib.util.spec_from_file_location('mod_dgi_example_%s' % name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    import imp
    return imp.load_source('mod_dgi_example_%s' % name, path)


def reset(module):
    module._state.update({'framework': None, 'result': None, 'player_events': None})


class HangarExampleTests(unittest.TestCase):
    def setUp(self):
        hangar_plugin._plugin_classes.clear()
        self.addCleanup(hangar_plugin._plugin_classes.clear)
        self.mod = load_example('hangar')
        reset(self.mod)
        self.registered = []
        tree = natives.Natives(mods=natives.Natives(dgi_example_hangar=natives.Natives(hangar=lambda: 4242)),
                               aliases=natives.Natives(common=natives.Natives(none=lambda: 1)))
        self.nat = natives.Natives(ViewModel=hangar_env.Model, R=tree, ViewComponent=hangar_env.ViewComponent,
                                   IUserMissionPlugin=hangar_env.IUserMissionPlugin,
                                   registerUserMissionPlugins=self.registered.extend)

    def start(self):
        framework = self.mod.build_framework(hangar_env.client(), hangar_natives=self.nat)
        self.mod._state['framework'] = framework
        return framework, self.mod.start(framework)

    def request(self, model, instance, request_id='ping-1'):
        payload = {'request_id': request_id, 'instance_id': instance, 'operation': 'ping', 'args': {'message': 'Ping'}}
        model.onRequest.fire({'request': json.dumps(payload)})
        return json.loads(model.values[1])['data']

    def test_registers_through_the_public_api_with_its_own_identity(self):
        framework, result = self.start()
        self.assertEqual(result.status, injector.ACTIVE)
        spec = framework.registry.get(self.mod.COMPONENT)
        self.assertEqual((spec.owner, spec.context, spec.transport, spec.resource),
                         ('net.driftkings.gameface.example.hangar', 'hangar', 'hangar_plugin', 'mods/dgi_example_hangar/hangar'))
        plugin, = self.registered
        self.assertEqual(plugin.getViewAlias(), 4242)
        self.assertEqual(plugin.getPathToResource(), 'coui://gui/gameface/mods/dgi_example_hangar/hangar_plugin.js')
        self.assertEqual(self.mod.start(framework).status, injector.ACTIVE)       # idempotent: the cached result

    def test_state_request_response_identity_and_disposal(self):
        framework, _ = self.start()
        presenter = self.registered[0]()
        presenter._onLoaded()
        model = presenter.getViewModel()
        self.assertEqual(model.values[0], 'DgiExampleHangar')
        initial = json.loads(model.values[1])
        self.assertEqual((initial['type'], initial['data']['greeting']), ('example.state', 'Hello, Gameface!'))
        model.onReady.fire()
        ack = json.loads(model.values[2])
        instance = ack['instance_id']
        self.assertTrue(re.match(r'^hangar#\d+$', instance))
        data = self.request(model, instance)
        self.assertEqual(data, {'request_id': 'ping-1', 'instance_id': instance,
                                'owner': 'net.driftkings.gameface.example.hangar', 'ok': True, 'value': {'message': 'Pong!'}})
        self.assertEqual(self.request(model, 'hangar#999999', 'ping-2')['error'], 'stale_instance')
        presenter._finalize()
        before = model.values[1]
        model.onRequest.fire({'request': json.dumps({'request_id': 'late', 'instance_id': instance, 'operation': 'ping', 'args': {}})})
        self.assertEqual(model.values[1], before)                                 # late request after disposal: ignored

    def test_unsupported_capability_is_reported_and_nothing_is_registered(self):
        framework = self.mod.build_framework(compatibility.ClientInfo('XX', None, ()), hangar_natives=natives.Natives())
        result = self.mod.start(framework)
        self.assertNotEqual(result.status, injector.ACTIVE)
        self.assertEqual(self.registered, [])

    def test_fini_removes_only_its_own_component_and_releases_everything(self):
        framework, _ = self.start()
        self.mod.fini()
        self.assertEqual(framework.registry.names(), [])
        self.assertFalse(self.registered[0].isPluginEnabled())
        self.assertIsNone(self.mod._state['framework'])
        self.mod.fini()                                                           # idempotent


class BattleExampleTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_example('battle')
        reset(self.mod)
        self.env = battle_env.Env()
        tree = natives.Natives(mods=natives.Natives(dgi_example_battle=natives.Natives(battle=lambda: 777)))
        self.nat = natives.Natives(**dict(self.env.nat.__dict__, R=tree))

    def start(self):
        framework = self.mod.build_framework(BATTLE_CLIENT, battle_natives=self.nat)
        self.mod._state['framework'] = framework
        return framework, self.mod.start(framework)

    def test_activation_installs_hooks_only_and_opens_no_window(self):
        framework, result = self.start()
        spec = framework.registry.get(self.mod.COMPONENT)
        self.assertEqual((result.status, spec.transport, spec.context, spec.owner),
                         (injector.ACTIVE, 'own_window', 'battle', 'net.driftkings.gameface.example.battle'))
        self.assertEqual(len(self.env.provider.onBattleSessionStart), 1)
        self.assertEqual(battle_env.Window.instances, [])

    def test_battle_window_bridge_and_battle_exit_cleanup(self):
        framework, _ = self.start()
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        window, = battle_env.Window.instances
        self.assertEqual(window.content.layoutID, 777)
        view = window.content
        view._onLoaded()
        model = view.getViewModel()
        self.assertEqual(model.values[0], 'DgiExampleBattle')
        self.assertEqual(json.loads(model.values[1])['type'], 'example.state')
        model.onReady.fire()
        self.assertEqual(json.loads(model.values[2])['ack'], 'onReady')
        self.env.provider.onBattleSessionStop.fire()                              # battle exit
        self.assertEqual(window.destroyed, 1)
        late = model.values[2]
        model.onReady.fire()
        self.assertEqual(model.values[2], late)                                   # disposed: late callback is a no-op

    def test_fini_unhooks_the_session_and_destroys_an_open_window(self):
        framework, _ = self.start()
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        window, = battle_env.Window.instances
        self.mod.fini()
        self.assertEqual(window.destroyed, 1)
        self.assertEqual(self.env.provider.onBattleSessionStart, [])
        self.assertEqual(self.env.provider.onBattleSessionStop, [])
        self.assertEqual(framework.registry.names(), [])

    def test_missing_native_is_unsupported(self):
        nat = natives.Natives(**dict((k, v) for k, v in self.nat.__dict__.items() if k != 'WindowImpl'))
        framework = self.mod.build_framework(BATTLE_CLIENT, battle_natives=nat)
        self.assertEqual(self.mod.start(framework).status, injector.UNSUPPORTED)
        self.assertEqual(self.env.provider.onBattleSessionStart, [])


if __name__ == '__main__':
    unittest.main()
