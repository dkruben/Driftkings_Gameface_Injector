# -*- coding: utf-8 -*-
"""
Battle transport: an OWNED Gameface window (``own_window``). EXPERIMENTAL.

Status: the window lifecycle below was extracted from the Battle probe that was observed in replays
(readiness through ``IAppLoader``, one deferred open, ``WindowImpl`` with the flags and layer of the client's own
HUD window, ordered disposal). It has NOT been validated in a live battle; nothing in this module proves that
the window is displayed or that it leaves mouse and keyboard input alone. Treat it as experimental until a real,
permitted battle run has been observed.

What it does: opens an independent WULF window whose content is a consumer-owned Gameface document, once per
battle, and destroys it when the battle ends, the view is finalized or the backend is unloaded. It is NOT an
injection into the native battle HUD document. It reads no player, vehicle or arena data and polls nothing.

Native contracts (client Python): ``RandomHUDWindow`` (``gui/impl/battle/random/hud.py``) is a ``WindowImpl`` created
with ``WindowFlags.WINDOW | WindowFlags.WINDOW_FULLSCREEN`` on ``WindowLayer.MARKER``; ``IBattleSessionProvider``
events ``onBattleSessionStart``/``onBattleSessionStop``; ``IAppLoader.getAppStateID`` and ``onGUIInitialized``.
The application state is assigned BEFORE ``showGUI`` runs and ``onGUIInitialized`` fires after it, so the window
request always leaves the current call stack through one ``BigWorld.callback`` tick and the state is re-verified there.

Optional bridge: when ``configure`` is given, the view carries the standard DGI payload model and an
:class:`instance.InstanceRuntime` binds a bridge channel to it (``configure(channel, sink)`` may return a disposer).
Without ``configure`` the window content is static.
"""
from __future__ import absolute_import

from .. import diagnostics, injector
from . import instance, native_resources, natives as natives_mod, wulf_model

REASON_BATTLE_END = 'battle_end'
REASON_SHUTDOWN = 'shutdown'
REASON_INIT_FAILED = 'init_failed'
REASON_VIEW_FINALIZED = 'view_finalized'
REASON_READY_UNAVAILABLE = 'ready_unavailable'
REASON_READY_EVENTS_EXCEEDED = 'ready_events_exceeded'
REASON_APP_NOT_INITIALIZED = 'app_not_initialized'
READY_EVENT_LIMIT = 256  # onGUIInitialized notifications tolerated while waiting for the battle application
_REQUIRED = ('ViewModel', 'R', 'WindowFlags', 'WindowLayer', 'WindowImpl', 'ViewComponent', 'get_session_provider',
             'get_app_loader', 'ApplicationStateID', 'BATTLE_APP_NS', 'callback')


class _Window(object):
    """State of one battle window; ``disposed`` turns every later callback into a no-op."""

    def __init__(self, window_id):
        self.id = window_id
        self.window = None
        self.runtime = None
        self.disposed = False
        self.waiting = False
        self.ready_events = 0
        self.ready_subs = []
        self.open_requested = False
        self.opened = False
        self.reason = None


class BattleWindowBackend(injector.Backend):
    transport = 'own_window'

    def __init__(self, component, configure=None, natives=None, collector=None):
        self._component = component
        self._configure = configure
        self._natives = natives
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._provider = None
        self._loader = None
        self._nat = None
        self._layout_id = None
        self._hooked = False
        self._current = None
        self.opened = 0
        self.closed = 0
        self.duplicates_refused = 0

    def is_supported(self):
        return True

    def load(self, spec):
        if self._hooked:
            return injector.BackendResult(injector.BACKEND_FAILED, 'battle window backend is already installed')
        try:
            nat = self._natives if self._natives is not None else natives_mod.load_battle()
        except ImportError as exc:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'battle window API unavailable: %s' % exc)
        missing = nat.missing(*_REQUIRED)
        if missing:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'missing natives: %s' % missing)
        try:
            layout_id = native_resources.resolve_resource(spec.resource, nat.R)
        except native_resources.ResourceError as exc:
            return injector.BackendResult(injector.BACKEND_FAILED, 'resource: %s' % exc)
        try:
            provider = nat.get_session_provider()
        except Exception as exc:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'battle session provider unavailable: %s' % exc)
        try:
            loader = nat.get_app_loader()
        except Exception as exc:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'application loader unavailable: %s' % exc)
        self._nat, self._layout_id, self._provider, self._loader = nat, layout_id, provider, loader
        provider.onBattleSessionStart += self._on_start
        provider.onBattleSessionStop += self._on_stop
        self._hooked = True
        self._lifecycle('battle.armed', 'session hooks installed (experimental); the window is requested only when the battle application is INITIALIZED')
        return injector.BackendResult(injector.BACKEND_OK, 'battle window hooks installed', disposer=self._unload)

    def _lifecycle(self, operation, message):
        self._diag.lifecycle(operation, message, component=self._component, context='battle')

    # -- session events --------------------------------------------------
    def _on_start(self, *args):
        if self._current is not None:
            self.duplicates_refused += 1
            self._lifecycle('battle.duplicate_refused', 'id=%s a window already exists; second start ignored' % self._current.id)
            return
        self._arm()

    def _on_stop(self, *args):
        current = self._current
        if current is not None:
            self._dispose(current, REASON_BATTLE_END)

    # -- readiness of the battle application (IAppLoader) ---------------------
    def _arm(self):
        current = _Window(instance.next_instance_id('battle_window'))
        self._current = current
        state = self._battle_app_state()
        if state is None:
            self._lifecycle('battle.ready.unavailable', 'id=%s battle application state unreadable; no window is created' % current.id)
            self._dispose(current, REASON_READY_UNAVAILABLE)
            return
        if state == self._nat.ApplicationStateID.INITIALIZED:
            self._request_open(current)
            return
        try:
            current.waiting = True
            event = self._loader.onGUIInitialized

            def handler(*args):
                self._on_gui_initialized(current)

            event += handler
            current.ready_subs.append((event, handler))
        except Exception as exc:
            self._diag.error('battle.ready.subscribe', diagnostics.CATEGORY_BACKEND, '%s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            self._dispose(current, REASON_READY_UNAVAILABLE)
            return
        self._lifecycle('battle.ready.waiting', 'id=%s waiting for onGUIInitialized only (no timer, no polling, limit=%d)' % (current.id, READY_EVENT_LIMIT))

    def _battle_app_state(self):
        try:
            return self._loader.getAppStateID(self._nat.BATTLE_APP_NS)
        except Exception as exc:
            self._diag.warning('battle.ready', diagnostics.CATEGORY_BACKEND, 'battle app state unreadable: %s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            return None

    def _on_gui_initialized(self, current):
        """Fired for ANY application, so the battle state is queried again."""
        if current.disposed or not current.waiting or self._current is not current:
            return
        current.ready_events += 1
        if current.ready_events > READY_EVENT_LIMIT:
            self._dispose(current, REASON_READY_EVENTS_EXCEEDED)
            return
        state = self._battle_app_state()
        if state is None:
            self._dispose(current, REASON_READY_UNAVAILABLE)
            return
        if state != self._nat.ApplicationStateID.INITIALIZED:
            return
        self._stop_waiting(current)
        self._request_open(current)

    def _stop_waiting(self, current):
        current.waiting = False
        subs, current.ready_subs = current.ready_subs, []
        for event, handler in subs:
            try:
                event -= handler
            except Exception as exc:
                self._diag.error('battle.ready.unsubscribe', diagnostics.CATEGORY_CLEANUP, str(exc), component=self._component, context='battle', cleanup='failed')

    def _request_open(self, current):
        """Schedule the single window creation one tick later, never from inside the notification that caused it."""
        if current.open_requested or current.disposed:
            return
        current.open_requested = True
        try:
            self._nat.callback(0.0, lambda: self._open_window(current))
        except Exception as exc:
            self._diag.warning('battle.ready', diagnostics.CATEGORY_BACKEND, 'deferred open unavailable: %s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            self._dispose(current, REASON_READY_UNAVAILABLE)  # no ordering guarantee without the tick: fail closed

    # -- window ---------------------------------------------------------------
    def _open_window(self, current):
        if current.disposed or self._current is not current or current.opened:
            return
        if self._battle_app_state() != self._nat.ApplicationStateID.INITIALIZED:
            self._lifecycle('battle.ready.revoked', 'id=%s battle app not INITIALIZED at the deferred open; no window is created' % current.id)
            self._dispose(current, REASON_APP_NOT_INITIALIZED)
            return
        current.opened = True
        nat, backend = self._nat, self
        kwargs = {'layoutID': self._layout_id}
        if self._configure is not None:
            kwargs['model'] = wulf_model.payload_model_class(nat.ViewModel, self._component)

        class DgiBattleView(nat.ViewComponent):
            def __init__(self):
                super(DgiBattleView, self).__init__(**kwargs)

            def _onLoaded(self, *args, **kw):
                super(DgiBattleView, self)._onLoaded(*args, **kw)
                backend._view_loaded(current, self)

            def _finalize(self):
                backend._view_finalized(current)
                super(DgiBattleView, self)._finalize()

        try:
            view = DgiBattleView()
            current.window = nat.WindowImpl(nat.WindowFlags.WINDOW | nat.WindowFlags.WINDOW_FULLSCREEN, content=view, layer=nat.WindowLayer.MARKER)
            self._lifecycle('battle.window.load', 'id=%s load requested' % current.id)
            current.window.load()
            self.opened += 1
        except Exception as exc:
            self._diag.error('battle.open', diagnostics.CATEGORY_BACKEND, '%s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            self._dispose(current, REASON_INIT_FAILED)

    def _view_loaded(self, current, view):
        if current.disposed or self._current is not current or self._configure is None or current.runtime is not None:
            return
        runtime = instance.InstanceRuntime('battle', self._component, view.getViewModel(), self._configure, self._diag)
        current.runtime = runtime
        try:
            runtime.attach()  # rolls itself back on failure
        except Exception:
            current.runtime = None  # already reported; the window itself is unaffected

    def _view_finalized(self, current):
        if not current.disposed and self._current is current:
            self._dispose(current, REASON_VIEW_FINALIZED)

    # -- disposal -------------------------------------------------------------
    def _dispose(self, current, reason):
        """Idempotent. Releases the readiness wait, the bridge and OWN window only. Returns True if cleanup succeeded."""
        if current.disposed:
            return True
        current.disposed = True
        current.reason = current.reason or reason
        if self._current is current:
            self._current = None
        ok = True
        if current.waiting:
            self._stop_waiting(current)
        runtime, current.runtime = current.runtime, None
        if runtime is not None and not runtime.dispose():
            ok = False
        window, current.window = current.window, None
        if window is not None:
            try:
                window.destroy()
                self.closed += 1
            except Exception as exc:
                ok = False
                self._diag.error('battle.window.destroy', diagnostics.CATEGORY_CLEANUP, 'window destroy failed: %s' % exc, component=self._component, context='battle', cleanup='failed')
        self._lifecycle('battle.dispose', 'id=%s reason=%s cleanup_ok=%s' % (current.id, current.reason, ok))
        return ok

    def _unload(self):
        provider, self._provider = self._provider, None
        if provider is not None:
            for event, handler in ((provider.onBattleSessionStart, self._on_start), (provider.onBattleSessionStop, self._on_stop)):
                try:
                    event -= handler
                except Exception as exc:
                    self._diag.error('battle.unload', diagnostics.CATEGORY_CLEANUP, str(exc), component=self._component, context='battle', cleanup='failed')
        self._hooked = False
        current = self._current
        if current is not None:
            self._dispose(current, REASON_SHUTDOWN)
