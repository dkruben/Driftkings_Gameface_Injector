# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: 78a39708c8d427f8c719b2e0331899ae651bbda36dda94eb475faa56a45657c8
"""Topography-only visible Battle panel (G4b, EXPERIMENTAL build variant ``-g4b-topography``): ``DgiBattleTopographyPanel``.

"Topography" is the localized name of the native Maps Training mode (``menu.mo`` key ``headerButtons/battle/types/mapsTraining``;
``gui/Scaleform/daapi/view/lobby/header/battle_selector_items.py:962``). Its native identity is
``ARENA_GUI_TYPE.MAPS_TRAINING == 25`` and ``ARENA_BONUS_TYPE.MAPS_TRAINING == 38`` (``common/constants.py:228, 308``).

A subclass of :class:`battle_panel.BattleVisiblePanelBackend`: it inherits, unchanged, the lifecycle validated in real replays
(``IAppLoader`` readiness, one deferred open, one ``WindowImpl`` with flags 1025, layer ``MARKER`` 3, no parent, the disposal order,
the read-only geometry diagnostics, the panel bridge and the six-transition focus limit). It adds only:

  * a fail-closed **eligibility guard** evaluated at the session start, BEFORE anything is armed, and again immediately before the
    window is created: exactly ``(gui type 25, bonus type 38)``, not a replay, a readable arena identity and the SAME arena identity
    at both points. Nothing is inferred from the HUD, the queue, a displayed name or ``SF_BATTLE`` alone;
  * session-change handling (a start with another arena identity while a probe is live disposes the old probe first);
  * a read-only record with every focus transition (``topography.focus.mode``).

It does not assume any ordering between the session events and the creation of the Battle application (the inherited readiness
handles both) and assumes only what the client itself relies on: ``BattleSessionProvider.start`` populates ``arenaVisitor`` before
it fires ``onBattleSessionStart`` (``gui/battle_control/battle_session.py:205-222``; the client chooses its controller repositories
from ``arenaVisitor.gui.guiType`` inside the same call, ``gui/battle_control/controllers/__init__.py:12-24``). If the data is not
there, the guard refuses (no panel); it is never relaxed.

Deliberately NOT done (same list as the probe): no key/mouse handler, no focus call, no hit-test or transparency API, no window
flag/layer/parent/size change, no GUI control mode, no cursor write, no timer or polling. Logs carry integers and booleans only
(no player, vehicle, room, account or replay data; the arena unique id is compared in memory and never logged).
"""
from __future__ import absolute_import
from .. import diagnostics, injector
from . import battle_panel, battle_probe
VIEW_NAME = 'DgiBattleTopographyPanel'
EXPECTED_GUI_TYPE = 25
EXPECTED_BONUS_TYPE = 38
REASON_NOT_ELIGIBLE = 'topography_not_eligible'
REASON_SESSION_CHANGED = 'session_changed'
REASON_SESSION_UNVERIFIABLE = 'session_unverifiable'
FOCUS_MODE_LIMIT = 8
PAYLOAD_MODE = 'topography_diagnostic'
try:
    _INT_TYPES = (int, long)
except NameError:
    _INT_TYPES = (
     int,)

def _is_int(value):
    return isinstance(value, _INT_TYPES) and not isinstance(value, bool)


SPENT_SESSIONS_KEPT = 16

class BattleTopographyPanelBackend(battle_panel.BattleVisiblePanelBackend):
    PAYLOAD_MODE = PAYLOAD_MODE

    def __init__(self, *args, **kwargs):
        battle_panel.BattleVisiblePanelBackend.__init__(self, *args, **kwargs)
        self._spent = []

    def load(self, spec):
        if getattr(spec, 'name', None) != VIEW_NAME:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'the Topography backend only serves %s' % VIEW_NAME)
        else:
            if not self._enabled:
                return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'the Topography variant is disabled (experimental build only)')
            nat = self._natives
            if nat is None:
                from . import natives as natives_mod
                try:
                    nat = natives_mod.load_battle()
                except ImportError as exc:
                    return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'battle window API unavailable: %s' % exc)

                self._natives = nat
            missing = nat.missing('get_arena_identity', 'get_player', 'ARENA_GUI_MAPS_TRAINING', 'ARENA_BONUS_MAPS_TRAINING')
            if missing:
                return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'arena identity natives unavailable: %s' % missing)
            if nat.ARENA_GUI_MAPS_TRAINING != EXPECTED_GUI_TYPE or nat.ARENA_BONUS_MAPS_TRAINING != EXPECTED_BONUS_TYPE:
                return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'the client constants differ from the pinned Topography identity (%r/%r): refusing to install' % (
                 nat.ARENA_GUI_MAPS_TRAINING,
                 nat.ARENA_BONUS_MAPS_TRAINING))
            return battle_probe.BattleInputProbeBackend.load(self, spec)

    def _judge(self):
        """``(eligible, session_key, text)``. ``session_key`` is the in-memory arena identity (None if unreadable); ``text`` carries
        integers and booleans only."""
        nat = self._nat
        try:
            raw = nat.get_arena_identity()
        except Exception as exc:
            return (
             False, None, 'arena identity unavailable (%s)' % type(exc).__name__)

        if not (isinstance(raw, tuple) and len(raw) == 4 and _is_int(raw[0]) and _is_int(raw[1]) and _is_int(raw[2]) and isinstance(raw[3], bool)):
            return (False, None, 'arena identity malformed')
        else:
            gui, bonus, uid, provider_replay = raw
            text = 'gui=%d bonus=%d' % (gui, bonus)
            key = uid if uid > 0 else None
            if key is None:
                return (False, None, text + ' session=unknown')
            reasons = []
            if provider_replay:
                reasons.append('provider_replay')
            reader = self._replay_state
            if reader is None:
                reasons.append('no_replay_reader')
            else:
                try:
                    value = reader()
                except Exception as exc:
                    reasons.append('replay_state_unavailable(%s)' % type(exc).__name__)
                else:
                    if not (isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], bool) and isinstance(value[1], bool)):
                        reasons.append('replay_state_malformed')
                    elif value[0] or value[1]:
                        reasons.append('replay')

            try:
                player = nat.get_player()
            except Exception:
                player = None

            if player is None:
                reasons.append('no_player')
            if gui != EXPECTED_GUI_TYPE:
                reasons.append('gui_type')
            if bonus != EXPECTED_BONUS_TYPE:
                reasons.append('bonus_type')
            if reasons:
                return (False, key, '%s refused=%s' % (text, (',').join(reasons)))
            return (
             True, key, text)

    def _on_start(self, *args):
        base = battle_probe.BattleInputProbeBackend
        eligible, key, text = self._judge()
        current = self._probe
        if current is not None:
            known = getattr(current, 'session_key', None)
            if key is None:
                self._diag.lifecycle('topography.session_unverifiable', 'id=%s a start event with an unreadable arena identity while a probe exists; the old probe is disposed and nothing is armed' % current.id, component=self._component, context='battle')
                self._dispose(current, REASON_SESSION_UNVERIFIABLE)
                self.refused += 1
                return
            if key != known:
                self._diag.lifecycle('topography.session_changed', 'id=%s the arena identity changed while a probe exists; the old probe is disposed first' % current.id, component=self._component, context='battle')
                self._dispose(current, REASON_SESSION_CHANGED)
            else:
                return base._on_start(self, *args)
        if not eligible:
            self.refused += 1
            self._diag.lifecycle('topography.refused', 'stage=session_start %s; nothing is armed' % text, component=self._component, context='battle')
            return
        else:
            if key in self._spent:
                self.refused += 1
                self._diag.lifecycle('topography.refused', 'stage=session_start %s refused=session_already_used; nothing is armed' % text, component=self._component, context='battle')
                return
            self._diag.lifecycle('topography.eligible', 'stage=session_start %s' % text, component=self._component, context='battle')
            self._spent.append(key)
            del self._spent[:-SPENT_SESSIONS_KEPT]
            base._on_start(self, *args)
            probe = self._probe
            if probe is not None:
                probe.session_key = key
                probe.topo_mode_lines = 0
                probe.topo_disabled = set()
            return

    def _open_window(self, probe):
        base = battle_probe.BattleInputProbeBackend
        if probe.disposed or self._probe is not probe or probe.window_opened:
            return base._open_window(self, probe)
        else:
            eligible, key, text = self._judge()
            same = key is not None and key == getattr(probe, 'session_key', None)
            self._diag.lifecycle('topography.guard', 'id=%s stage=open eligible=%s same_session=%s %s' % (
             probe.id, bool(eligible and same), same, text), component=self._component, context='battle')
            if not (eligible and same):
                self.refused += 1
                self._diag.lifecycle('topography.refused', 'id=%s stage=open no window is created' % probe.id, component=self._component, context='battle')
                self._dispose(probe, REASON_NOT_ELIGIBLE if eligible is False else REASON_SESSION_CHANGED)
                return
            return base._open_window(self, probe)

    def _on_focus(self, probe, focused):
        before = probe.focus_changes
        battle_probe.BattleInputProbeBackend._on_focus(self, probe, focused)
        if probe.focus_changes == before:
            return
        try:
            self._focus_mode_line(probe, focused)
        except Exception as exc:
            self._diag.warning('topography.focus', diagnostics.CATEGORY_BACKEND, 'mode record failed: %s: %s' % (
             type(exc).__name__, exc), component=self._component, context='battle')

    def _focus_mode_line(self, probe, focused):
        lines = getattr(probe, 'topo_mode_lines', FOCUS_MODE_LIMIT)
        if lines >= FOCUS_MODE_LIMIT:
            return
        else:
            probe.topo_mode_lines = lines + 1
            disabled = getattr(probe, 'topo_disabled', None)
            if disabled is None:
                disabled = probe.topo_disabled = set()
            mode = self._mode_text(probe)
            cursor = 'unavailable'
            reader = getattr(self._nat, 'get_cursor_visible', None)
            if reader is not None:
                if 'cursor' in disabled:
                    cursor = 'disabled'
                else:
                    try:
                        cursor = str(bool(reader()))
                    except Exception as exc:
                        disabled.add('cursor')
                        cursor = 'disabled'
                        self._diag.lifecycle('topography.focus.disabled', 'id=%s channel=cursor reason=%s' % (probe.id, type(exc).__name__), component=self._component, context='battle')

            state = self._battle_app_state()
            self._diag.lifecycle('topography.focus.mode', 'id=%s n=%d focused=%s %s cursor_visible=%s app=%s' % (
             probe.id, probe.focus_changes, bool(focused), mode, cursor, battle_probe._STATE_NAMES.get(state, state)), component=self._component, context='battle')
            return
