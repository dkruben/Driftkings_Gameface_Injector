# -*- coding: utf-8 -*-
"""Generic Battle window backend (EXPERIMENTAL). Simulated natives only: this proves the lifecycle logic and the
cleanup paths, NOT that a real client shows the window or that input is unaffected."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))

from driftkings_gameface import Framework, compatibility, diagnostics, injector  # noqa: E402
from driftkings_gameface.adapters import battle_window, natives  # noqa: E402

RESOURCE = 'mods/dgi/battle_example'
Event = None


class Ev(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self

    def __isub__(self, handler):
        self.remove(handler)
        return self

    def fire(self, *args):
        for handler in list(self):
            handler(*args)


class State(object):
    NOT_CREATED, INITIALIZING, INITIALIZED = 0, 1, 2


class Window(object):
    instances = []

    def __init__(self, flags, content=None, layer=None):
        self.flags, self.content, self.layer = flags, content, layer
        self.loaded = self.destroyed = 0
        self.fail_destroy = False
        Window.instances.append(self)

    def load(self):
        self.loaded += 1

    def destroy(self):
        self.destroyed += 1
        if self.fail_destroy:
            raise RuntimeError('destroy failed')


class Model(object):
    def __init__(self, properties, commands):
        self.values = []
        self._initialize()

    def _initialize(self):
        pass

    def _addStringProperty(self, name, value):
        self.values.append(value)

    def _addCommand(self, name):
        return Ev()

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
        self.layoutID = layoutID
        self._model = model() if model is not None else None

    def getViewModel(self):
        return self._model

    def _onLoaded(self, *args, **kwargs):
        pass

    def _finalize(self):
        pass


class Provider(object):
    def __init__(self):
        self.onBattleSessionStart, self.onBattleSessionStop = Ev(), Ev()


class Loader(object):
    def __init__(self, state):
        self.state = state
        self.onGUIInitialized = Ev()
        self.fail = False

    def getAppStateID(self, ns):
        if self.fail:
            raise RuntimeError('state unreadable')
        return self.state


class Env(object):
    """Simulated natives plus a manual one-shot ``BigWorld.callback`` queue."""

    def __init__(self, state=State.INITIALIZED, resource_id=555):
        Window.instances = []
        self.provider, self.loader, self.queue = Provider(), Loader(state), []
        tree = natives.Natives(mods=natives.Natives(dgi=natives.Natives(battle_example=lambda: resource_id)))
        self.nat = natives.Natives(
            ViewModel=Model, R=tree, WindowFlags=natives.Natives(WINDOW=1, WINDOW_FULLSCREEN=1024),
            WindowLayer=natives.Natives(MARKER=3), WindowImpl=Window, ViewComponent=ViewComponent,
            get_session_provider=lambda: self.provider, get_app_loader=lambda: self.loader,
            ApplicationStateID=State, BATTLE_APP_NS='sf_battle',
            callback=lambda delay, fn: self.queue.append((delay, fn)))

    def tick(self):
        queue, self.queue = self.queue, []
        for _delay, fn in queue:
            fn()


def spec(framework=None):
    return Framework(compatibility.ClientInfo('XX', None, ())).registry.build('Hud', 'owner.a', 'battle', RESOURCE)


class BattleWindowTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.diag = diagnostics.DiagnosticsCollector()

    def backend(self, configure=None, nat=None):
        return battle_window.BattleWindowBackend('dgi_battle', configure, nat or self.env.nat, self.diag)

    def load(self, backend):
        return backend.load(spec())

    def test_load_installs_hooks_and_opens_nothing_until_a_battle_starts(self):
        backend = self.backend()
        result = self.load(backend)
        self.assertEqual(result.status, injector.BACKEND_OK)
        self.assertEqual(len(self.env.provider.onBattleSessionStart), 1)
        self.assertEqual(Window.instances, [])
        self.assertEqual(self.load(backend).status, injector.BACKEND_FAILED)     # second install refused

    def test_missing_natives_and_missing_resource_are_controlled_failures(self):
        nat = natives.Natives(**dict((k, v) for k, v in self.env.nat.__dict__.items() if k != 'WindowImpl'))
        self.assertEqual(self.load(self.backend(nat=nat)).status, injector.BACKEND_UNSUPPORTED)
        nat = natives.Natives(**dict(self.env.nat.__dict__, R=natives.Natives()))
        self.assertEqual(self.load(self.backend(nat=nat)).status, injector.BACKEND_FAILED)
        failing = self.backend()
        failing._natives = None
        original = natives.load_battle
        try:
            def boom():
                raise ImportError('gui.app_loader')
            natives.load_battle = boom
            self.assertEqual(self.load(failing).status, injector.BACKEND_UNSUPPORTED)
        finally:
            natives.load_battle = original
        self.assertEqual(self.env.provider.onBattleSessionStart, [])

    def test_open_is_deferred_one_tick_with_the_hud_window_flags_and_layer(self):
        backend = self.backend()
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.assertEqual(Window.instances, [])                       # never created inside the notification
        self.assertEqual(len(self.env.queue), 1)
        self.env.tick()
        window, = Window.instances
        self.assertEqual((window.flags, window.layer, window.loaded), (1 | 1024, 3, 1))
        self.assertEqual(window.content.layoutID, 555)
        self.assertIsNone(window.content.getViewModel())             # static content: no model without configure
        self.assertEqual(backend.opened, 1)

    def test_waits_for_the_battle_application_and_ignores_other_applications(self):
        env = self.env = Env(State.INITIALIZING)
        backend = self.backend()
        self.load(backend)
        env.provider.onBattleSessionStart.fire()
        self.assertEqual(env.queue, [])
        env.loader.onGUIInitialized.fire()                           # another application initialised
        self.assertEqual(env.queue, [])
        env.loader.state = State.INITIALIZED
        env.loader.onGUIInitialized.fire()
        self.assertEqual(len(env.queue), 1)
        self.assertEqual(env.loader.onGUIInitialized, [])            # the wait released its subscription
        env.loader.onGUIInitialized.fire()                           # late duplicate: ignored
        self.assertEqual(len(env.queue), 1)
        env.tick()
        self.assertEqual(len(Window.instances), 1)

    def test_revoked_readiness_at_the_deferred_open_creates_no_window(self):
        backend = self.backend()
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.env.loader.state = State.INITIALIZING
        self.env.tick()
        self.assertEqual(Window.instances, [])
        self.assertIsNone(backend._current)

    def test_unreadable_state_and_too_many_notifications_fail_closed(self):
        backend = self.backend()
        self.load(backend)
        self.env.loader.fail = True
        self.env.provider.onBattleSessionStart.fire()
        self.assertEqual((Window.instances, self.env.queue, backend._current), ([], [], None))
        self.env.loader.fail = False
        self.env.loader.state = State.INITIALIZING
        self.env.provider.onBattleSessionStart.fire()
        for _ in range(battle_window.READY_EVENT_LIMIT + 1):
            self.env.loader.onGUIInitialized.fire()
        self.assertIsNone(backend._current)
        self.assertEqual(self.env.loader.onGUIInitialized, [])

    def test_battle_end_destroys_once_and_a_late_open_is_a_no_op(self):
        backend = self.backend()
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.env.provider.onBattleSessionStop.fire()                 # battle ended before the deferred tick
        self.env.tick()
        self.assertEqual(Window.instances, [])
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        window, = Window.instances
        self.env.provider.onBattleSessionStop.fire()
        self.env.provider.onBattleSessionStop.fire()
        self.assertEqual(window.destroyed, 1)
        self.assertEqual(backend.closed, 1)

    def test_repeated_battles_and_a_duplicate_start(self):
        backend = self.backend()
        self.load(backend)
        for _ in range(3):
            self.env.provider.onBattleSessionStart.fire()
            self.env.provider.onBattleSessionStart.fire()            # duplicate start while one exists
            self.env.tick()
            self.env.provider.onBattleSessionStop.fire()
        self.assertEqual([w.destroyed for w in Window.instances], [1, 1, 1])
        self.assertEqual((backend.opened, backend.closed, backend.duplicates_refused), (3, 3, 3))

    def test_view_finalization_by_the_client_disposes_the_window_state(self):
        backend = self.backend()
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        window = Window.instances[0]
        window.content._finalize()
        self.assertIsNone(backend._current)
        self.assertEqual(window.destroyed, 1)

    def test_optional_bridge_binds_configure_and_disposes_it_before_the_window(self):
        order = []

        def configure(channel, sink):
            channel.register_command('onReady', lambda: sink.send_ack('ready'))
            channel.publish('example.state', {'x': 1})
            return lambda: order.append('consumer')
        backend = self.backend(configure)
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        window = Window.instances[0]
        window.destroy_orig = window.destroy
        window.destroy = lambda: (order.append('window'), window.destroy_orig())
        view = window.content
        model = view.getViewModel()
        self.assertEqual(model.values[0], 'dgi_battle')
        self.assertIsNone(backend._current.runtime)
        view._onLoaded()
        self.assertIn('"type":"example.state"', model.values[1])
        model.onReady.fire()
        self.assertEqual(model.values[2], 'ready')
        view._onLoaded()                                             # repeated notification: a single bridge
        self.env.provider.onBattleSessionStop.fire()
        self.assertEqual(order, ['consumer', 'window'])

    def test_a_failing_configure_does_not_break_the_window(self):
        def configure(channel, sink):
            raise ValueError('consumer bug')
        backend = self.backend(configure)
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        Window.instances[0].content._onLoaded()
        self.assertIsNone(backend._current.runtime)
        self.assertEqual(Window.instances[0].destroyed, 0)
        self.assertTrue(self.diag.records(category=diagnostics.CATEGORY_BACKEND))
        self.env.provider.onBattleSessionStop.fire()
        self.assertEqual(Window.instances[0].destroyed, 1)

    def test_destroy_failure_is_reported_and_state_is_released(self):
        backend = self.backend()
        self.load(backend)
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        Window.instances[0].fail_destroy = True
        self.env.provider.onBattleSessionStop.fire()
        self.assertIsNone(backend._current)
        self.assertTrue(self.diag.records(category=diagnostics.CATEGORY_CLEANUP))

    def test_through_the_framework_facade_and_unload(self):
        backend = self.backend()
        client = compatibility.ClientInfo('XX', None, (compatibility.API_WULF_VIEW, compatibility.API_WULF_WINDOW, compatibility.API_RESOURCE_TREE))
        framework = Framework(client, backends={'own_window': backend})
        framework.register_view('Hud', 'owner.a', 'battle', RESOURCE, transport='own_window')
        self.assertEqual(framework.activate('Hud', 'battle').status, 'ACTIVE')
        self.env.provider.onBattleSessionStart.fire()
        self.env.tick()
        self.assertEqual(framework.remove_view('Hud', 'owner.a').status, injector.INACTIVE)
        self.assertEqual((self.env.provider.onBattleSessionStart, self.env.provider.onBattleSessionStop), ([], []))
        self.assertEqual(Window.instances[0].destroyed, 1)
        self.assertNotIn('Hud', framework.registry)
        self.env.provider.onBattleSessionStart.fire()                # hooks are gone: nothing happens
        self.env.tick()
        self.assertEqual(len(Window.instances), 1)

    def test_module_source_has_no_input_polling_or_telemetry_surface(self):
        path = os.path.join(ROOT, 'src', 'python', 'driftkings_gameface', 'adapters', 'battle_window.py')
        with open(path, 'rb') as handle:
            code = re.sub(r'(?s)""".*?"""', '', handle.read().decode('utf-8'))
        for forbidden in ('tryFocus', 'onFocusChanged', 'mcursor', 'BigWorld', 'player', 'arena', 'Telemetry', 'serverTime', 'cancelCallback'):
            self.assertNotIn(forbidden, code, forbidden)


if __name__ == '__main__':
    unittest.main()
