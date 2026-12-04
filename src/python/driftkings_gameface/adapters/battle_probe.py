# -*- coding: utf-8 -*-
"""
P1 Battle Input Probe: an OBSERVATIONAL, explicitly gated, visually empty owned window (``own_window``).
Purpose: give a future, separately authorised runtime test the first real answers about an independent DGI
Gameface window in Battle (focus behaviour, clean teardown). It proves NOTHING about input transparency by
itself: an empty DOM does not make the native window transparent to mouse or keyboard input.
Native APIs used (all SOURCE-VERIFIED in the CT/EU client Python, read-only):
  * ``WindowImpl(WINDOW | WINDOW_FULLSCREEN, content=view, layer=MARKER)`` - exactly the inner window of the
    native HUD (``gui/impl/battle/random/hud.py``), NO parent, no area, no name;
  * ``window.load()`` and ``window.destroy()``;
  * ``window.onFocusChanged`` (event fired from ``Window._cFocusChanged``) and the read-only properties
    ``isFocused``, ``size``, ``position``, ``layer``, ``windowFlags`` - all optional and guarded;
  * ``IBattleSessionProvider.onBattleSessionStart/onBattleSessionStop`` for the lifecycle;
  * window readiness (poc.10): the client's own application-state service, ``IAppLoader`` (resolved through
    ``dependency``): ``getAppStateID(APP_NAME_SPACE.SF_BATTLE)`` and the event ``onGUIInitialized`` (``gui/app_loader/loader.py``).
    ``ApplicationStateID.INITIALIZED`` is the moment at which the client itself creates its HUD windows (including a MARKER-layer
    ``WindowImpl``). The state is assigned BEFORE ``space.showGUI`` runs and ``onGUIInitialized`` fires AFTER it, so the state alone
    is not trusted: the window request always leaves the current call stack through ONE ``BigWorld.callback(0.0, ...)`` tick and
    the state is re-verified there. The probe never polls and never uses a timer to guess readiness. The main-window properties
    are only READ for bounded diagnostics (``probe.diag.*``); they do not gate anything (poc.9 showed that
    ``windowStatus == LOADED and isReady`` was never true although the client's own windows loaded);
  * ``natives.callback`` (``BigWorld.callback``) only to defer ONE self-disposal out of a native focus callback.
Read-only geometry diagnostics (poc.11, ``probe.geo.*``): ``window.size/position/globalPosition``, the P1 events
``onSizeChanged``/``onPositionChanged``, ``BigWorld.windowSize()``, ``windowsManager.findWindows`` (MARKER windows and main
windows: class name, uniqueID, layer, flags, parent presence, status, focus, size, position), and the control-mode state
``player.isForcedGuiControlMode()`` / ``player.inputHandler.isDetached``. They are read inside events that already exist (the
deferred open, ``_onLoaded``, dispose, the two P1 geometry events), never polled, bounded to ``GEO_LIMIT`` lines per probe,
and a failing read only disables its own channel. ``windowSize`` is a wrapper value: it is never interpreted as the hit-test area.
Deliberately NOT used: ``tryFocus``, ``show``/``hide``, parent/layer changes, GUI control mode, key or mouse
handlers, any hit-test or transparency API, any monkey-patch of native classes. A static test enforces this.
Safety model: the backend refuses to load unless constructed with ``enabled=True`` (a diagnostic build only).
Focus transitions are counted; beyond ``focus_limit`` the probe stops observing and disposes its own window.
That automatic teardown is a DEFENSIVE measure: it cannot detect mouse/keyboard interference and must not be
described as a kill-switch for input problems.
"""
from __future__ import absolute_import

from .. import diagnostics, injector
from . import instance, native_resources, natives as natives_mod

DEFAULT_FOCUS_LIMIT = 6          # focus changes tolerated per battle; the 7th triggers the self-disposal
REASON_BATTLE_END = 'battle_end'
REASON_SHUTDOWN = 'shutdown'
REASON_FOCUS_LIMIT = 'focus_limit_exceeded'
REASON_INIT_FAILED = 'init_failed'
REASON_VIEW_FINALIZED = 'view_finalized'
REASON_READY_UNAVAILABLE = 'ready_unavailable'
REASON_READY_EVENTS_EXCEEDED = 'ready_events_exceeded'
REASON_APP_NOT_INITIALIZED = 'app_not_initialized'
READY_EVENT_LIMIT = 256          # notifications tolerated while waiting (and by the read-only window diagnostics)
DIAG_LIMIT = 40                  # ``probe.diag.*`` entries per probe instance (lifecycle entries are never suppressed)
_STATE_NAMES = {0: 'NOT_CREATED', 1: 'INITIALIZING', 2: 'INITIALIZED'}
GEO_LIMIT = 30                   # ``probe.geo.*`` entries per probe instance (then one ``probe.geo.truncated``)
GEO_MAX_WINDOWS = 8              # windows listed per snapshot (then ``+N``)
SNAPSHOT_PRE_OPEN, SNAPSHOT_POST_LOADED, SNAPSHOT_DISPOSE = 'pre_open', 'post_loaded', 'dispose'
SNAPSHOT_COUNT = 3
# A window can be discovered by ``findWindows`` while its Python constructor is still running (poc.8 real run:
# ``AttributeError: _Window__windowStatus``): the slots ``__windowStatus``/``__isReady``/``onReady`` are assigned only at
# ``frameworks/wulf/windows_system/window.py:114-123``. For the read-only diagnostics such a read is reported as ``unset``.
_PRIVATE_WINDOW_STATE = '_Window__'   # prefix of the (name-mangled) slots of ``frameworks.wulf.Window``


class _Probe(object):
    """State of one probe window; ``disposed`` makes every callback after disposal a no-op."""

    def __init__(self, probe_id):
        self.id = probe_id
        self.window = None
        self.focus_event = None
        self.focus_changes = 0
        self.disposed = False
        self.config_logged = False
        self.reason = None
        self.waiting = False             # waiting for ``onGUIInitialized`` of the battle application
        self.ready_events = 0
        self.ready_subs = []             # (event, handler) pairs owned by the readiness wait (``onGUIInitialized``)
        self.diag_subs = []              # read-only diagnostic observers of the windows manager / main window ``onReady``
        self.diag_lines = 0
        self.diag_truncated = False
        self.diag_events = 0
        self.last_app_state = None
        self.last_windows = None
        self.geo_lines = 0
        self.geo_truncated = False
        self.geo_disabled = set()        # diagnostic channels switched off by a failing read (never the probe itself)
        self.geo_subs = []               # (event, handler) pairs on the P1 window: onSizeChanged / onPositionChanged
        self.geo_last = {}               # last logged P1 size / position (only real changes are logged)
        self.snapshots = set()           # snapshot points already taken (each exactly once)
        self.open_requested = False      # the single window creation of this probe has been scheduled/done
        self.window_opened = False       # ``_open_window`` ran for this probe (a repeated invocation is a no-op)


class BattleInputProbeBackend(injector.Backend):
    transport = 'own_window'
    SNAPSHOT_COUNT = SNAPSHOT_COUNT      # snapshots whose log room is reserved (a subclass taking more raises it)

    def __init__(self, component, enabled=False, natives=None, collector=None, focus_limit=DEFAULT_FOCUS_LIMIT):
        self._component = component
        self._enabled = bool(enabled)
        self._natives = natives
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._focus_limit = int(focus_limit)
        self._provider = None
        self._nat = None
        self._layout_id = None
        self._hooked = False
        self._probe = None
        self._wm = None
        self._loader = None
        self.opened = 0
        self.closed = 0
        self.duplicates_refused = 0

    # -- Backend ---------------------------------------------------------
    def is_supported(self):
        return True

    def load(self, spec):
        if not self._enabled:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED,
                                          'battle input probe is disabled (diagnostic build only)')
        if self._hooked:
            return injector.BackendResult(injector.BACKEND_FAILED, 'battle input probe is already installed')
        try:
            nat = self._natives if self._natives is not None else natives_mod.load_battle()
        except ImportError as exc:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'battle window API unavailable: %s' % exc)
        missing = nat.missing('ViewModel', 'R', 'WindowFlags', 'WindowLayer', 'WindowImpl', 'ViewComponent', 'get_session_provider', 'get_app_loader', 'ApplicationStateID', 'BATTLE_APP_NS', 'callback')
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
        windows_manager = None                       # optional: read-only diagnostics only, never a readiness gate
        getter = getattr(nat, 'get_windows_manager', None)
        if getter is not None and hasattr(nat, 'WindowStatus'):
            try:
                windows_manager = getter()
            except Exception:
                windows_manager = None
        self._nat, self._layout_id, self._provider, self._loader, self._wm = nat, layout_id, provider, loader, windows_manager
        provider.onBattleSessionStart += self._on_start
        provider.onBattleSessionStop += self._on_stop
        self._hooked = True
        self._diag.lifecycle('probe.armed', 'battle session hooks installed; the window is requested only when the battle application is INITIALIZED (IAppLoader)', component=self._component, context='battle')
        return injector.BackendResult(injector.BACKEND_OK, 'battle input probe hooks installed',
                                      disposer=self._unload)

    # -- session events --------------------------------------------------
    def _on_start(self, *args):
        if self._probe is not None:
            self.duplicates_refused += 1
            self._diag.lifecycle('probe.duplicate_refused', 'id=%s a probe window already exists; second start ignored' % self._probe.id, component=self._component, context='battle')
            return
        self._arm()

    def _on_stop(self, *args):
        probe = self._probe
        if probe is not None:
            self._dispose(probe, REASON_BATTLE_END)

    # -- readiness of the battle application (IAppLoader) -------------------------------------------
    def _arm(self):
        """Battle session started: open (deferred, re-verified) when the battle app is INITIALIZED, else wait for its event."""
        probe = _Probe(instance.next_instance_id('probe'))
        self._probe = probe
        state = self._battle_app_state()
        if state is None:
            self._diag.lifecycle('probe.ready.unavailable', 'id=%s battle application state cannot be read; no window is created' % probe.id, component=self._component, context='battle')
            self._dispose(probe, REASON_READY_UNAVAILABLE)
            return
        self._note_app_state(probe, state, 'session_start')
        self._start_window_diagnostics(probe)
        if state == self._nat.ApplicationStateID.INITIALIZED:
            # The state is assigned BEFORE ``showGUI`` and ``onGUIInitialized`` fires after it: if the session started inside
            # that call, the query alone does not prove that showGUI finished. The open therefore always leaves the current
            # call stack (one tick) and is re-verified there.
            self._diag.lifecycle('probe.ready.confirmed', 'id=%s via=immediate-state battle app already INITIALIZED; open is deferred one tick and re-verified (the state alone does not prove showGUI finished)' % probe.id, component=self._component, context='battle')
            self._request_open(probe)
            return
        try:
            probe.waiting = True
            event = self._loader.onGUIInitialized

            def handler(*args):
                self._on_gui_initialized(probe)

            event += handler
            probe.ready_subs.append((event, handler))
        except Exception as exc:
            self._diag.error('probe.ready.subscribe', diagnostics.CATEGORY_BACKEND, '%s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            self._dispose(probe, REASON_READY_UNAVAILABLE)
            return
        self._diag.lifecycle('probe.ready.waiting', 'id=%s battle app is %s; waiting for onGUIInitialized only (no timer, no polling, limit=%d notifications)' % (probe.id, _STATE_NAMES.get(state, state), READY_EVENT_LIMIT), component=self._component, context='battle')

    def _battle_app_state(self):
        """``ApplicationStateID`` of the battle application, or ``None`` when it cannot be read (fail closed)."""
        try:
            return self._loader.getAppStateID(self._nat.BATTLE_APP_NS)
        except Exception as exc:
            self._diag.warning('probe.ready', diagnostics.CATEGORY_BACKEND, 'battle app state unreadable: %s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            return None

    def _on_gui_initialized(self, probe):
        """``IAppLoader.onGUIInitialized`` (no arguments; fired for ANY application, so the battle state is re-queried)."""
        if probe.disposed or not probe.waiting or self._probe is not probe:
            return                                   # late or duplicate delivery: rejected
        probe.ready_events += 1
        if probe.ready_events > READY_EVENT_LIMIT:
            self._cancel_wait(probe, REASON_READY_EVENTS_EXCEEDED)
            self._dispose(probe, REASON_READY_EVENTS_EXCEEDED)
            return
        state = self._battle_app_state()
        if state is None:
            self._cancel_wait(probe, REASON_READY_UNAVAILABLE)
            self._dispose(probe, REASON_READY_UNAVAILABLE)
            return
        self._diag_line(probe, 'probe.diag.gui_initialized', 'onGUIInitialized delivered; battle app is %s' % _STATE_NAMES.get(state, state))
        self._note_app_state(probe, state, 'onGUIInitialized')
        if state != self._nat.ApplicationStateID.INITIALIZED:
            return                                   # another application (for example the lobby) initialised: ignored
        self._stop_waiting(probe)
        self._diag.lifecycle('probe.ready.confirmed', 'id=%s via=onGUIInitialized battle app INITIALIZED and showGUI done after %d notification(s)' % (probe.id, probe.ready_events), component=self._component, context='battle')
        self._request_open(probe)

    def _stop_waiting(self, probe):
        probe.waiting = False
        subs, probe.ready_subs = probe.ready_subs, []
        for event, handler in subs:
            try:
                event -= handler
            except Exception as exc:
                self._diag.error('probe.ready.unsubscribe', diagnostics.CATEGORY_CLEANUP, str(exc), component=self._component, context='battle', cleanup='failed')

    def _cancel_wait(self, probe, reason):
        if probe.waiting:
            self._stop_waiting(probe)
            self._diag.lifecycle('probe.ready.cancelled', 'id=%s reason=%s after %d notification(s); no window was created' % (probe.id, reason, probe.ready_events), component=self._component, context='battle')

    def _request_open(self, probe):
        """Schedule the single window creation one tick later (never from inside the notification that caused it)."""
        if probe.open_requested or probe.disposed:
            return
        probe.open_requested = True
        try:
            self._nat.callback(0.0, lambda: self._open_window(probe))
        except Exception as exc:
            self._diag.warning('probe.ready', diagnostics.CATEGORY_BACKEND, 'deferred open unavailable: %s: %s' % (type(exc).__name__, exc), component=self._component, context='battle')
            self._dispose(probe, REASON_READY_UNAVAILABLE)      # no ordering guarantee without the tick: fail closed

    # -- bounded, read-only diagnostics ---------------------------------------------------------------
    def _diag_line(self, probe, kind, detail):
        if probe.diag_lines >= DIAG_LIMIT:
            if not probe.diag_truncated:
                probe.diag_truncated = True
                self._diag.lifecycle('probe.diag.truncated', 'id=%s further diagnostic entries are suppressed (limit %d)' % (probe.id, DIAG_LIMIT), component=self._component, context='battle')
            return
        probe.diag_lines += 1
        self._diag.lifecycle(kind, 'id=%s %s' % (probe.id, detail), component=self._component, context='battle')

    def _note_app_state(self, probe, state, via):
        if state != probe.last_app_state:
            previous, probe.last_app_state = probe.last_app_state, state
            self._diag_line(probe, 'probe.diag.app', 'battle app state %s -> %s via=%s' % (
                '-' if previous is None else _STATE_NAMES.get(previous, previous), _STATE_NAMES.get(state, state), via))

    def _start_window_diagnostics(self, probe):
        """Observe the main window only to LOG its status/isReady transitions; nothing here decides anything."""
        if self._wm is None:
            return
        try:
            event = self._wm.onWindowStatusChanged

            def handler(*args):
                self._on_window_event(probe)

            event += handler
            probe.diag_subs.append((event, handler))
        except Exception:
            return
        self._on_window_event(probe)

    def _main_windows_text(self):
        """``'uid:status/ready,...'`` of the main windows (``unset`` while a window is still under construction), or ``None``."""
        nat = self._nat
        windows = self._wm.findWindows(lambda w: w.typeFlag == nat.WindowFlags.MAIN_WINDOW) or ()
        parts = []
        for window in windows:
            try:
                uid = window.uniqueID
            except Exception:
                uid = '?'
            try:
                status = window.windowStatus
                ready = window.isReady
            except AttributeError as exc:
                if _PRIVATE_WINDOW_STATE not in str(exc):
                    raise
                status = ready = 'unset'
            parts.append('%s:%s/%s' % (uid, status, ready))
        return ','.join(parts) if parts else 'none'

    def _on_window_event(self, probe):
        if probe.disposed or self._probe is not probe:
            return                                   # late notification: rejected
        probe.diag_events += 1
        if probe.diag_events > READY_EVENT_LIMIT:
            self._release_diag(probe)
            self._diag_line(probe, 'probe.diag.mainwindow', 'observation stopped after %d notifications' % READY_EVENT_LIMIT)
            return
        try:
            text = self._main_windows_text()
            self._watch_main_windows(probe)
        except Exception as exc:                     # diagnostics must never affect the probe: stop observing, say so once
            self._release_diag(probe)
            self._diag_line(probe, 'probe.diag.mainwindow', 'observation disabled: %s: %s' % (type(exc).__name__, exc))
            return
        if text != probe.last_windows:
            probe.last_windows = text
            self._diag_line(probe, 'probe.diag.mainwindow', 'main window status/ready (uid:status/isReady) = %s' % text)

    def _watch_main_windows(self, probe):
        """Subscribe (once per window) to ``onReady`` of every complete main window, to log ``isReady`` turning true."""
        nat = self._nat
        windows = self._wm.findWindows(lambda w: w.typeFlag == nat.WindowFlags.MAIN_WINDOW) or ()
        for window in windows:
            event = getattr(window, 'onReady', None)       # does not exist yet while the window is under construction
            if event is None or any(e is event for e, _h in probe.diag_subs):
                continue

            def handler(*args):
                self._on_window_event(probe)

            event += handler
            probe.diag_subs.append((event, handler))

    def _release_diag(self, probe):
        subs, probe.diag_subs = probe.diag_subs, []
        for event, handler in subs:
            try:
                event -= handler
            except Exception as exc:
                self._diag.error('probe.diag.unsubscribe', diagnostics.CATEGORY_CLEANUP, str(exc),
                                 component=self._component, context='battle', cleanup='failed')

    # -- read-only geometry diagnostics (poc.11) ---------------------------------------------------------
    def _geo_line(self, probe, kind, detail, snapshot=False):
        """At most ``GEO_LIMIT`` lines per probe. Event and failure lines may never use the room reserved for the three
        snapshots (two lines each, those still to come) nor the single truncation line, so every snapshot is always written."""
        if not snapshot:
            reserve = 2 * (self.SNAPSHOT_COUNT - len(probe.snapshots)) + 1
            if probe.geo_lines >= GEO_LIMIT - reserve:
                if not probe.geo_truncated:
                    probe.geo_truncated = True
                    self._diag.lifecycle('probe.geo.truncated', 'id=%s further geometry entries are suppressed (limit %d)' % (probe.id, GEO_LIMIT), component=self._component, context='battle')
                    probe.geo_lines += 1
                return
        elif probe.geo_lines >= GEO_LIMIT:
            return
        probe.geo_lines += 1
        self._diag.lifecycle(kind, 'id=%s %s' % (probe.id, detail), component=self._component, context='battle')

    def _geo_disable(self, probe, channel, exc):
        """A failing read switches off only its own channel (one line); the probe and the Battle session are untouched."""
        if channel not in probe.geo_disabled:
            probe.geo_disabled.add(channel)
            self._geo_line(probe, 'probe.geo.disabled', 'channel=%s reason=%s' % (channel, exc if isinstance(exc, str) else type(exc).__name__))

    @staticmethod
    def _field(reader):
        """One guarded value as text: ``unset`` for the construction race, ``n/a`` for anything unavailable."""
        try:
            return str(reader())
        except AttributeError as exc:
            return 'unset' if _PRIVATE_WINDOW_STATE in str(exc) else 'n/a'
        except Exception:
            return 'n/a'

    def _viewport_text(self, probe):
        if 'viewport' in probe.geo_disabled:
            return 'disabled'
        getter = getattr(self._nat, 'get_viewport_size', None)
        if getter is None:
            self._geo_disable(probe, 'viewport', 'native_missing')
            return 'disabled'
        try:
            size = getter()
            return '(%s, %s)' % (size[0], size[1])
        except Exception as exc:
            self._geo_disable(probe, 'viewport', exc)
            return 'disabled'

    def _mode_text(self, probe):
        """``forced_gui=<bool> detached=<bool>`` (read-only; ``n/a`` while there is no avatar)."""
        if 'mode' in probe.geo_disabled:
            return 'forced_gui=disabled detached=disabled'
        getter = getattr(self._nat, 'get_player', None)
        if getter is None:
            self._geo_disable(probe, 'mode', 'native_missing')
            return 'forced_gui=disabled detached=disabled'
        try:
            player = getter()
        except Exception as exc:
            self._geo_disable(probe, 'mode', exc)
            return 'forced_gui=disabled detached=disabled'
        forced = self._field(lambda: bool(player.isForcedGuiControlMode()))
        detached = self._field(lambda: bool(player.inputHandler.isDetached))
        return 'forced_gui=%s detached=%s' % (forced, detached)

    def _window_role(self, window, p1):
        """Identity or class name, never the layer alone: P1 (the very object), HUD, SFW (wrapper), MAIN, OTHER-<class>."""
        if p1 is not None and window is p1:
            return 'P1'
        name = ''.join(c for c in type(window).__name__ if c.isalnum() or c == '_')[:32]
        if name == 'RandomHUDWindow':
            return 'HUD'
        if name == 'SFWindow':
            return 'SFW'
        if self._field(lambda: window.typeFlag == self._nat.WindowFlags.MAIN_WINDOW) == 'True':
            return 'MAIN'
        return 'OTHER-' + name

    def _inventory_text(self, probe, p1):
        nat = self._nat
        marker, main = nat.WindowLayer.MARKER, nat.WindowFlags.MAIN_WINDOW
        windows = self._wm.findWindows(lambda w: getattr(w, 'layer', None) == marker or getattr(w, 'typeFlag', None) == main) or ()
        rows = []
        for window in windows:
            uid = self._field(lambda: window.uniqueID)
            rows.append((int(uid) if uid.isdigit() else 1 << 30, uid, window))
        rows.sort(key=lambda row: row[0])
        parts = []
        for _order, uid, window in rows[:GEO_MAX_WINDOWS]:
            text = '%s#%s:L%s:F%s:P%s:S%s:foc=%s:sz=%s:pos=%s' % (
                self._window_role(window, p1), uid,
                self._field(lambda: window.layer), self._field(lambda: window.windowFlags),
                self._field(lambda: 'yes' if window.parent is not None else 'no'), self._field(lambda: window.windowStatus),
                self._field(lambda: 1 if window.isFocused else 0), self._field(lambda: tuple(window.size)),
                self._field(lambda: tuple(window.position)))
            if p1 is not None and window is p1:
                text += ':gp=%s' % self._field(lambda: tuple(window.globalPosition))
            parts.append(text)
        if len(rows) > GEO_MAX_WINDOWS:
            parts.append('+%d' % (len(rows) - GEO_MAX_WINDOWS))
        return ' '.join(parts) if parts else 'none'

    def _geo_snapshot(self, probe, point, p1=None):
        """One snapshot per point and valid P1 session; every read is guarded, nothing is modified."""
        if point in probe.snapshots:
            return
        probe.snapshots.add(point)
        p1 = p1 if p1 is not None else probe.window
        try:
            self._geo_line(probe, 'probe.geo.viewport', 'point=%s viewport=%s' % (point, self._viewport_text(probe)), snapshot=True)
            if 'inventory' in probe.geo_disabled:
                inventory = 'disabled'
            elif self._wm is None:
                self._geo_disable(probe, 'inventory', 'windows_manager_unavailable')
                inventory = 'disabled'
            else:
                try:
                    inventory = self._inventory_text(probe, p1)
                except Exception as exc:
                    self._geo_disable(probe, 'inventory', exc)
                    inventory = 'disabled'
            self._geo_line(probe, 'probe.geo.snapshot', 'point=%s %s app=%s windows=[%s]' % (
                point, self._mode_text(probe), _STATE_NAMES.get(probe.last_app_state, probe.last_app_state), inventory),
                snapshot=True)
        except Exception as exc:                     # diagnostics must never reach the probe or the Battle session
            self._geo_disable(probe, 'snapshot', exc)

    def _subscribe_geometry(self, probe):
        """Attach to the P1 window's own size/position events (only to the window this probe created)."""
        window = probe.window
        for attr, kind in (('onSizeChanged', 'probe.geo.p1_size'), ('onPositionChanged', 'probe.geo.p1_pos')):
            event = getattr(window, attr, None)
            if event is None:
                self._geo_disable(probe, attr, 'event_missing')
                continue
            try:
                handler = self._geometry_handler(probe, kind)
                event += handler
                probe.geo_subs.append((event, handler))
            except Exception as exc:
                self._geo_disable(probe, attr, exc)

    def _geometry_handler(self, probe, kind):
        def handler(*args):
            if probe.disposed or kind in probe.geo_disabled:
                return                               # late event after disposal / disabled channel: rejected
            try:
                values = (args[-2], args[-1])        # (uniqueID, a, b): the new values
                if probe.geo_last.get(kind) == values:
                    return                           # only real changes are logged
                probe.geo_last[kind] = values
                label = 'size' if kind.endswith('size') else 'pos'
                self._geo_line(probe, kind, '%s=(%s, %s)' % (label, values[0], values[1]))
            except Exception as exc:
                self._geo_disable(probe, kind, exc)
        return handler

    def _release_geo(self, probe):
        subs, probe.geo_subs = probe.geo_subs, []
        for event, handler in subs:
            try:
                event -= handler
            except Exception as exc:
                self._diag.error('probe.geo.unsubscribe', diagnostics.CATEGORY_CLEANUP, str(exc), component=self._component, context='battle', cleanup='failed')

    # -- window ----------------------------------------------------------
    def _open_window(self, probe):
        if probe.disposed or self._probe is not probe:
            return                                   # the battle ended before the deferred open: nothing is created
        if probe.window_opened:
            return                                   # the same queued callback ran twice: never a second window
        state = self._battle_app_state()
        if state != self._nat.ApplicationStateID.INITIALIZED:
            self._diag.lifecycle('probe.ready.revoked', 'id=%s battle app is %s at the deferred open; no window is created' % (probe.id, _STATE_NAMES.get(state, state)), component=self._component, context='battle')
            self._dispose(probe, REASON_APP_NOT_INITIALIZED)
            return
        probe.window_opened = True
        nat, backend, layout_id = self._nat, self, self._layout_id
        self._geo_snapshot(probe, SNAPSHOT_PRE_OPEN)                   # immediately before probe.create (read-only)
        self._diag.lifecycle('probe.create', 'id=%s component=%s limit=%d' % (probe.id, self._component, self._focus_limit), component=self._component, context='battle')

        class DgiProbeView(nat.ViewComponent):
            """Visually empty content view: no model, no children, no input code."""

            def __init__(self):
                super(DgiProbeView, self).__init__(**backend._view_kwargs(probe))

            def _onLoaded(self, *args, **kwargs):
                super(DgiProbeView, self)._onLoaded(*args, **kwargs)
                backend._view_loaded(probe, self)

            def _finalize(self):
                backend._view_finalized(probe)
                super(DgiProbeView, self)._finalize()

        try:
            view = DgiProbeView()
            window = nat.WindowImpl(nat.WindowFlags.WINDOW | nat.WindowFlags.WINDOW_FULLSCREEN,
                                    content=view, layer=nat.WindowLayer.MARKER)
            probe.window = window
            self._subscribe_focus(probe)
            self._subscribe_geometry(probe)
            self._diag.lifecycle('probe.window.load', 'id=%s load requested' % probe.id,
                                 component=self._component, context='battle')
            window.load()
            self.opened += 1
        except Exception as exc:
            self._diag.error('probe.open', diagnostics.CATEGORY_BACKEND, '%s: %s' % (type(exc).__name__, exc),
                             component=self._component, context='battle')
            self._dispose(probe, REASON_INIT_FAILED)

    def _subscribe_focus(self, probe):
        event = getattr(probe.window, 'onFocusChanged', None)
        if event is None:
            self._diag.lifecycle('probe.focus.unavailable', 'id=%s window has no onFocusChanged; focus is NOT observed' % probe.id, component=self._component, context='battle')
            return
        def handler(focused, _probe=probe):
            self._on_focus(_probe, focused)

        event += handler
        probe.focus_event = (event, handler)

    def _view_loaded(self, probe, view=None):
        if probe.disposed or probe.config_logged or self._probe is not probe:
            return                                   # stale callback (closed before the view finished loading)
        probe.config_logged = True
        self._diag.lifecycle('probe.window.loaded', 'id=%s Gameface view reported loaded (_onLoaded); this, not load(), is the confirmation' % probe.id, component=self._component, context='battle')
        window = probe.window
        parts = []
        for label, attr in (('size', 'size'), ('position', 'position'), ('layer', 'layer'), ('flags', 'windowFlags'), ('focused', 'isFocused')):
            try:
                parts.append('%s=%s' % (label, getattr(window, attr)))
            except Exception as exc:
                parts.append('%s=unavailable(%s)' % (label, type(exc).__name__))
        parts.append('viewport=%s' % self._viewport_text(probe))
        self._diag.lifecycle('probe.window.config', 'id=%s %s' % (probe.id, ' '.join(parts)),
                             component=self._component, context='battle')
        self._geo_snapshot(probe, SNAPSHOT_POST_LOADED)                # immediately after probe.window.loaded/config
        self._run_hook(probe, self._after_view_loaded, view)

    # -- extension points (the ONLY three; no-ops here, so the probe behaves exactly as before) ------------------------
    def _view_kwargs(self, probe):
        """Keyword arguments of the content view (hook 1). The probe view has no model."""
        return {'layoutID': self._layout_id}

    def _after_view_loaded(self, probe, view):
        """Hook 2: called once, after ``probe.window.loaded``/``config`` and the post_loaded snapshot."""

    def _before_dispose(self, probe):
        """Hook 3: called once during the disposal, before ``probe.dispose`` and the window destruction."""

    def _run_hook(self, probe, hook, *args):
        try:
            hook(probe, *args)
        except Exception as exc:                     # an extension may never break the lifecycle or the Battle session
            self._diag.error('probe.hook', diagnostics.CATEGORY_BACKEND, '%s: %s' % (type(exc).__name__, exc),
                             component=self._component, context='battle')

    def _view_finalized(self, probe):
        if not probe.disposed and self._probe is probe:
            self._dispose(probe, REASON_VIEW_FINALIZED)

    # -- focus observation -----------------------------------------------
    def _on_focus(self, probe, focused):
        if probe.disposed:
            return                                   # callback after disposal: rejected
        probe.focus_changes += 1
        self._diag.lifecycle('probe.focus.changed', 'id=%s n=%d focused=%s' % (probe.id, probe.focus_changes, bool(focused)),
                             component=self._component, context='battle')
        if probe.focus_changes > self._focus_limit:
            probe.reason = REASON_FOCUS_LIMIT
            self._unsubscribe_focus(probe)           # stop observing immediately
            callback = getattr(self._nat, 'callback', None)
            if callback is not None:
                try:
                    callback(0.0, lambda: self._dispose(probe, REASON_FOCUS_LIMIT))   # leave the native callback first
                    return
                except Exception as exc:
                    self._diag.warning('probe.focus', diagnostics.CATEGORY_BACKEND, 'deferred disposal failed: %s' % exc,
                                       component=self._component, context='battle')
            self._dispose(probe, REASON_FOCUS_LIMIT)

    def _unsubscribe_focus(self, probe):
        """Remove OUR handler from the window's event (idempotent; a failure is reported, never raised)."""
        holder, probe.focus_event = probe.focus_event, None
        if holder is None:
            return True
        event, handler = holder
        try:
            event -= handler
            return True
        except Exception as exc:
            self._diag.error('probe.focus.unsubscribe', diagnostics.CATEGORY_CLEANUP, str(exc),
                             component=self._component, context='battle', cleanup='failed')
            return False

    # -- disposal --------------------------------------------------------
    def _dispose(self, probe, reason):
        """Idempotent. Stops observing, records the teardown focus state, destroys OWN window only."""
        if probe.disposed:
            return True
        probe.disposed = True
        if probe.reason is None:
            probe.reason = reason
        if self._probe is probe:
            self._probe = None
        window = probe.window
        try:
            focused = window.isFocused if window is not None else 'n/a'
        except Exception as exc:
            focused = 'unavailable(%s)' % type(exc).__name__
        if SNAPSHOT_PRE_OPEN in probe.snapshots and window is not None:
            self._geo_snapshot(probe, SNAPSHOT_DISPOSE, window)        # at the beginning of the disposal
        self._release_geo(probe)
        self._cancel_wait(probe, probe.reason)
        self._release_diag(probe)
        self._unsubscribe_focus(probe)
        self._run_hook(probe, self._before_dispose)
        self._diag.lifecycle('probe.dispose', 'id=%s reason=%s focus_changes=%d focused_at_teardown=%s' % (
            probe.id, probe.reason, probe.focus_changes, focused), component=self._component, context='battle')
        ok = True
        probe.window = None
        if window is not None:
            try:
                window.destroy()
                self.closed += 1
            except Exception as exc:
                ok = False
                self._diag.error('probe.window.destroy', diagnostics.CATEGORY_CLEANUP, 'window destroy failed: %s' % exc, component=self._component, context='battle', cleanup='failed')
        self._diag.lifecycle('probe.window.destroy', 'id=%s %s' % (
            probe.id, ('destroyed' if ok else 'FAILED') if window is not None else 'not created'), component=self._component, context='battle')
        return ok

    def _unload(self):
        provider, self._provider = self._provider, None
        if provider is not None:
            for event, handler in ((provider.onBattleSessionStart, self._on_start), (provider.onBattleSessionStop, self._on_stop)):
                try:
                    event -= handler
                except Exception as exc:
                    self._diag.error('probe.unload', diagnostics.CATEGORY_CLEANUP, str(exc), component=self._component, context='battle', cleanup='failed')
        self._hooked = False
        probe = self._probe
        if probe is not None:
            self._dispose(probe, REASON_SHUTDOWN)
