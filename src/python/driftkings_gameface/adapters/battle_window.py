# -*- coding: utf-8 -*-
"""
Battle transport: an OWNED Gameface window (``own_window``).
IMPORTANT - what this is and is not: this opens an independent WULF window whose
content is a DGI-owned Gameface document. It is NOT an injection into the native
battle HUD document; no native battle file is touched or replaced. Phase 1B found
no native injection hook for the battle HUD.
Native contracts used (CT 2.4.2 / EU 2.4.1 sources): ``RandomHUDWindow`` in
``gui/impl/battle/random/hud.py`` is a ``WindowImpl`` created with
``WindowFlags.WINDOW | WindowFlags.WINDOW_FULLSCREEN`` on ``WindowLayer.MARKER``
(``gui/impl/battle/random/__init__.py``); ``WindowImpl(wndFlags, content=..., layer=...)``
and ``Window.load()/destroy()`` come from ``gui/impl/pub/window_impl.py`` and
``frameworks/wulf``. Lifecycle events: ``IBattleSessionProvider.onBattleSessionStart`` /
``onBattleSessionStop`` (``gui/battle_control/battle_session.py``).
Unverified (Phase 2B): that the window is displayed above/below the HUD as intended, that
it never intercepts input (the document sets ``pointer-events:none``), and its behaviour in
replays or non-random modes.
"""
from __future__ import absolute_import

from .. import diagnostics, injector
from . import instance, native_resources, natives as natives_mod, wulf_model


class BattleWindowBackend(injector.Backend):
    transport = 'own_window'

    def __init__(self, component, configure, natives=None, collector=None, session_filter=None):
        self._component = component
        self._configure = configure
        self._natives = natives
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._session_filter = session_filter       # optional callable(provider) -> bool
        self._provider = None
        self._nat = None
        self._layout_id = None
        self._window = None
        self._runtime = None
        self.opened = 0
        self.closed = 0

    def is_supported(self):
        return True

    def load(self, spec):
        try:
            nat = self._natives if self._natives is not None else natives_mod.load_battle()
        except ImportError as exc:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'battle window API unavailable: %s' % exc)
        missing = nat.missing('ViewModel', 'R', 'WindowFlags', 'WindowLayer', 'WindowImpl', 'ViewComponent', 'get_session_provider')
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
        self._nat, self._layout_id, self._provider = nat, layout_id, provider
        provider.onBattleSessionStart += self._on_start
        provider.onBattleSessionStop += self._on_stop
        return injector.BackendResult(injector.BACKEND_OK, 'battle session hooks installed', disposer=self._unload)

    # -- battle session events -------------------------------------------
    def _on_start(self, *args):
        if self._session_filter is not None:
            try:
                if not self._session_filter(self._provider):
                    self._diag.info('battle.skip', 'battle context filtered out', component=self._component, context='battle')
                    return
            except Exception as exc:
                self._diag.warning('battle.filter', diagnostics.CATEGORY_BACKEND, str(exc), component=self._component, context='battle')
                return
        self._open()

    def _on_stop(self, *args):
        self._close()

    def _open(self):
        if self._window is not None:
            self._diag.warning('battle.open', diagnostics.CATEGORY_STATE, 'battle window already open; duplicate start ignored', component=self._component, context='battle')
            return
        nat = self._nat
        backend = self
        model_class = wulf_model.payload_model_class(nat.ViewModel, self._component)
        layout_id = self._layout_id

        class DgiBattleView(nat.ViewComponent):
            def __init__(self):
                super(DgiBattleView, self).__init__(layoutID=layout_id, model=model_class)

            def _onLoaded(self, *args, **kwargs):
                super(DgiBattleView, self)._onLoaded(*args, **kwargs)
                backend._view_loaded(self)

            def _finalize(self):
                backend._view_finalized(self)
                super(DgiBattleView, self)._finalize()

        try:
            view = DgiBattleView()
            window = nat.WindowImpl(nat.WindowFlags.WINDOW | nat.WindowFlags.WINDOW_FULLSCREEN,
                                    content=view, layer=nat.WindowLayer.MARKER)
            self._window = window
            window.load()
            self.opened += 1
        except Exception as exc:
            self._diag.error('battle.open', diagnostics.CATEGORY_BACKEND,
                             '%s: %s' % (type(exc).__name__, exc), component=self._component,
                             context='battle')
            self._close()

    def _close(self):
        window, self._window = self._window, None
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            runtime.dispose()
        if window is not None:
            try:
                window.destroy()
                self.closed += 1
            except Exception as exc:
                self._diag.error('battle.close', diagnostics.CATEGORY_CLEANUP, 'window destroy failed: %s' % exc, component=self._component, context='battle', cleanup='failed')

    def _view_loaded(self, view):
        if self._window is None:
            return   # closed before the view finished loading: do not attach (stale callback)
        runtime = instance.InstanceRuntime('battle', self._component, view.getViewModel(),
                                           self._configure, self._diag)
        self._runtime = runtime
        try:
            runtime.attach()
        except Exception:
            self._runtime = None

    def _view_finalized(self, view):
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            runtime.dispose()

    def _unload(self):
        provider = self._provider
        if provider is not None:
            for event, handler in ((provider.onBattleSessionStart, self._on_start),
                                   (provider.onBattleSessionStop, self._on_stop)):
                try:
                    event -= handler
                except Exception as exc:
                    self._diag.error('battle.unload', diagnostics.CATEGORY_CLEANUP, str(exc), component=self._component, context='battle', cleanup='failed')
        self._provider = None
        self._close()
