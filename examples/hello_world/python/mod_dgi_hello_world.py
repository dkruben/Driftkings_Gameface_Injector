# -*- coding: utf-8 -*-
"""DGI example consumer mod (EXPERIMENTAL proof of concept).

Hangar: "Driftkings System Monitor" (diagnostic panel fed by real runtime data).
Battle: "Driftkings Battle Telemetry" (own_window transport; DISABLED by default until native input
transparency is verified in a client, see BATTLE_ACTIVATION_ENABLED).

Uses the DGI framework (package net.driftkings.gameface_poc); it contains no injection
engine of its own, no OpenWG import and no dependency on Driftkings SettingsLab.
Entry points ``init``/``fini`` are called by the client for ``gui/mods/mod_*.pyc``.
"""
import json
import logging

_log = logging.getLogger('DGI/HelloWorld')   # logger name kept: existing log filters keep working
_log.addHandler(logging.NullHandler())   # the client's root logger handles output

TELEMETRY_COMPONENT = 'dgi_battle_telemetry'     # battle Battle Telemetry
TELEMETRY_PAYLOAD_VERSION = 1
MONITOR_COMPONENT = 'dgi_system_monitor'         # hangar System Monitor
MONITOR_PAYLOAD_VERSION = 1
BASE_URL = 'coui://gui/gameface/mods/dgi/hello_world/'
PLUGIN_URL = BASE_URL + 'hangar_plugin.js'

# INPUT SAFETY GATE. The battle window is a fullscreen Gameface window; whether it lets mouse and
# keyboard reach the game is UNVERIFIED in a real client (docs/BATTLE_HITTEST_RESEARCH.md).
# Fail closed: the battle component is registered but never activated, no battle hook is installed
# and no listener is created while this is False. Switch it only for a separately authorised,
# controlled test (and rebuild); unit tests cannot establish input safety.
BATTLE_ACTIVATION_ENABLED = False

# DIAGNOSTIC BUILD ONLY. The P1 Battle Input Probe is an observational, visually empty owned window used by a future,
# separately authorised runtime test (docs/BATTLE_INPUT_VALIDATION_PLAN.md). It is False in every normal build; the
# diagnostic variant is produced by build_tools/build_poc.py --probe (which rewrites this one constant in a temporary
# copy and labels the artefact "-probe"). There is deliberately no runtime/configuration switch. It must never be True
# together with BATTLE_ACTIVATION_ENABLED: in that case NEITHER battle component is activated.
BATTLE_INPUT_PROBE_ENABLED = False
PROBE_COMPONENT = 'dgi_battle_input_probe'

# DIAGNOSTIC BUILD ONLY. The visible Battle panel ``DgiBattleVisiblePanel`` is a non-interactive Gameface panel shown
# in the same single P1 window slot as the probe (it extends the probe lifecycle). It needs BATTLE_INPUT_PROBE_ENABLED=True,
# refuses to run with BATTLE_ACTIVATION_ENABLED=True, is activated ONLY by the replay bootstrap (never by the login flow)
# and additionally re-checks the replay state when the window would open (fail closed). It is False in every normal build,
# whose package does not even contain the panel resources; the diagnostic variant is produced by
# ``build_tools/build_poc.py --probe``, which rewrites this one constant in a temporary copy. No runtime switch exists.
BATTLE_VISIBLE_PANEL_ENABLED = False
PANEL_COMPONENT = 'dgi_battle_panel'
PANEL_VIEW_NAME = 'DgiBattleVisiblePanel'
PROBE_VIEW_NAME = 'DgiBattleInputProbe'

# EXPERIMENTAL G4b BUILD ONLY. The Topography-only visible panel ``DgiBattleTopographyPanel`` (Topography is the localized name of
# the native Maps Training mode, arena GUI type 25 / bonus type 38). It is armed only for a verified, non-replay Topography Battle
# session, validated at the session start and again immediately before the window is created (adapters/battle_topography.py). It
# needs BATTLE_INPUT_PROBE_ENABLED=True, refuses BATTLE_ACTIVATION_ENABLED=True and BATTLE_VISIBLE_PANEL_ENABLED=True, never runs
# for a replay launch, and is installed through the login flow (session hooks only). It is False in every normal build and in the
# replay build; the experimental variant is produced by ``build_tools/build_poc.py --g4b-topography``, which rewrites this one
# constant in a temporary copy. No runtime or configuration switch exists.
BATTLE_TOPOGRAPHY_PANEL_ENABLED = False
TOPOGRAPHY_VIEW_NAME = 'DgiBattleTopographyPanel'

# Explicit opt-in: every capability rule is still "source-verified only" until Phase 2B.
ALLOW_UNVALIDATED = True

_state = {'framework': None, 'started': False, 'subscribed': False, 'results': {}, 'mode': None,
          'replay_outcome': None}


def battle_gate_conflict():
    """``None`` if the three Battle gates are a permitted combination, else the reason why NOTHING must be activated."""
    if BATTLE_ACTIVATION_ENABLED and BATTLE_INPUT_PROBE_ENABLED:
        return 'BATTLE_ACTIVATION_ENABLED and BATTLE_INPUT_PROBE_ENABLED are both True'
    if BATTLE_VISIBLE_PANEL_ENABLED and BATTLE_ACTIVATION_ENABLED:
        return 'BATTLE_VISIBLE_PANEL_ENABLED and BATTLE_ACTIVATION_ENABLED are both True'
    if BATTLE_VISIBLE_PANEL_ENABLED and not BATTLE_INPUT_PROBE_ENABLED:
        return 'BATTLE_VISIBLE_PANEL_ENABLED requires BATTLE_INPUT_PROBE_ENABLED'
    if BATTLE_TOPOGRAPHY_PANEL_ENABLED and BATTLE_ACTIVATION_ENABLED:
        return 'BATTLE_TOPOGRAPHY_PANEL_ENABLED and BATTLE_ACTIVATION_ENABLED are both True'
    if BATTLE_TOPOGRAPHY_PANEL_ENABLED and BATTLE_VISIBLE_PANEL_ENABLED:
        return 'BATTLE_TOPOGRAPHY_PANEL_ENABLED and BATTLE_VISIBLE_PANEL_ENABLED are both True'
    if BATTLE_TOPOGRAPHY_PANEL_ENABLED and not BATTLE_INPUT_PROBE_ENABLED:
        return 'BATTLE_TOPOGRAPHY_PANEL_ENABLED requires BATTLE_INPUT_PROBE_ENABLED'
    return None


def read_replay_state(replay_module=None):
    """``(playing, launched_as_replay)`` as two bools; raises if it cannot be read (the panel then fails closed).

    ``BattleReplay.isPlaying()`` is the native predicate of a running replay (also used by ``gui/app_loader/observers.py``);
    ``g_replayCtrl.isLoading`` is, in the CT sources, ``getAutoStartFileName()`` non-empty: a launch-time flag that stays
    true for the whole direct-replay session (it is NOT a 'currently loading' state). The file name is never read here.
    """
    if replay_module is None:
        import BattleReplay as replay_module
    controller = replay_module.g_replayCtrl
    if controller is None:
        raise RuntimeError('replay controller not created')
    return bool(replay_module.isPlaying()), bool(controller.isLoading)


def make_telemetry_configure(source_factory):
    """DGI ``configure(channel, sink)`` hook of the Battle Telemetry (one call per battle window).

    ``source_factory()`` returns a telemetry source (``start(listener) -> snapshot`` / ``stop()``);
    the production one is ``driftkings_gameface.adapters.battle_telemetry.BattleTelemetrySource``.
    Values the source cannot provide are published as ``null`` (the panel shows ``N/A``).
    """

    def configure(channel, sink):
        state = {'disposed': False, 'source': None, 'error': None}

        def build_payload(snapshot):
            return {'version': TELEMETRY_PAYLOAD_VERSION, 'component': TELEMETRY_COMPONENT,
                    'context': 'battle', 'battle_time': snapshot.get('battle_time'),
                    'damage': snapshot.get('damage'), 'shots': snapshot.get('shots'),
                    'error': state['error']}

        def publish(snapshot, reason):
            if state['disposed']:
                return None                                # late update after disposal: rejected
            outcome = channel.publish('telemetry', build_payload(snapshot))
            _log.debug('telemetry publish outcome=%s (reason=%s)', outcome, reason)
            return outcome

        def on_ready(arg=None):
            if state['disposed']:
                return
            _log.info('onReady command received from JavaScript (context=battle)')
            try:
                sink.send_ack(json.dumps({'v': 1, 'ack': 'onReady', 'context': 'battle',
                                          'component': TELEMETRY_COMPONENT}))
                _log.info('acknowledgment written to the model (context=battle)')
            except Exception as exc:
                _log.warning('acknowledgment not delivered (context=battle): %s', exc)

        def dispose():
            state['disposed'] = True                       # first: callbacks in flight are rejected
            source, state['source'] = state['source'], None
            if source is not None:
                source.stop()

        channel.register_command('onReady', on_ready)
        empty = {'battle_time': None, 'damage': None, 'shots': None}
        try:
            source = source_factory()
            state['source'] = source
            initial = source.start(lambda snap: publish(snap, 'update'))
        except Exception as exc:
            state['error'] = 'telemetry_unavailable'
            _log.warning('telemetry source could not start: %s: %s', type(exc).__name__, exc)
            dispose_source, state['source'] = state['source'], None
            if dispose_source is not None:
                try:
                    dispose_source.stop()
                except Exception:
                    _log.exception('telemetry source cleanup failed')
            initial = empty
        outcome = publish(initial, 'attach')
        _log.info('telemetry payload publish outcome=%s (context=battle)', outcome)
        return dispose

    return configure


def default_telemetry_source():
    from driftkings_gameface.adapters.battle_telemetry import BattleTelemetrySource
    return BattleTelemetrySource(component=TELEMETRY_COMPONENT)


def _client_block(client):
    """``{realm, version}`` from the client info detected natively, or ``None`` when unknown."""
    realm = getattr(client, 'realm', None)
    if not realm:
        return None
    version = getattr(client, 'version', None)
    text = '.'.join(str(part) for part in version) if version else None
    return {'realm': str(realm), 'version': text}


def _injector_block():
    """DGI identity, two independent version domains (each read from its single authoritative source):

    ``version`` - the framework version, ``driftkings_gameface.__version__``;
    ``build``   - the experimental distribution label from the generated ``driftkings_gameface.build_info``
                  (``None`` in an unpackaged source tree). Neither value is written anywhere else.
    ``None`` is returned only when the framework version itself cannot be read.
    """
    try:
        import driftkings_gameface
        version = driftkings_gameface.__version__
    except Exception:
        return None
    try:
        from driftkings_gameface import build_info
        build = build_info.BUILD_VERSION
    except Exception:
        build = None
    return {'name': 'DGI', 'version': str(version), 'build': None if build is None else str(build), 'experimental': True}


def make_monitor_configure(client, count_views):
    """DGI ``configure(channel, sink)`` hook of the System Monitor (one call per hangar instance).

    ``count_views()`` returns the number of live DGI-owned views (or ``None`` if unknown); it is
    evaluated when a payload is built, never polled.
    """

    def configure(channel, sink):
        state = {'disposed': False, 'handshake_error': None}

        def build_payload():
            try:
                count = count_views()
            except Exception as exc:
                _log.warning('view counter unavailable: %s', exc)
                count = None
            return {'version': MONITOR_PAYLOAD_VERSION, 'component': MONITOR_COMPONENT, 'context': 'hangar',
                    'client': _client_block(client), 'injector': _injector_block(),
                    'views': None if count is None else {'active': int(count)},
                    'error': state['handshake_error']}

        def publish(reason):
            if state['disposed']:
                return None
            outcome = channel.publish('monitor', build_payload())
            _log.info('monitor payload publish outcome=%s (reason=%s id=%s)', outcome, reason, getattr(channel, 'instance_id', '?'))
            return outcome

        def on_ready(arg=None):
            if state['disposed']:
                return                                    # late callback after disposal: rejected
            iid = getattr(channel, 'instance_id', '?')
            _log.info('onReady command received from JavaScript (context=hangar id=%s)', iid)
            try:
                sink.send_ack(json.dumps({'v': 1, 'ack': 'onReady', 'context': 'hangar',
                                          'component': MONITOR_COMPONENT, 'instance_id': iid}))
                _log.info('acknowledgment written to the model (context=hangar id=%s)', iid)
                state['handshake_error'] = None
            except Exception as exc:
                state['handshake_error'] = 'ack_failed'
                _log.warning('acknowledgment not delivered (context=hangar id=%s): %s', iid, exc)
            publish('onReady')                            # refresh values (deduplicated when unchanged)

        def dispose():
            if state['disposed']:
                return
            state['disposed'] = True                      # callbacks still in flight are rejected from now on

        channel.register_command('onReady', on_ready)
        channel.register_command('request_ping', lambda args: {'message': 'Python Pong'},
                                 arg_type='object', required=True,
                                 validator=lambda args: args == {'message': 'Gameface Ping'})
        publish('attach')
        return dispose

    return configure


def _quarantined_battle_backend():
    """The ``own_window`` backend used when the legacy Battle Telemetry transport is not packaged (experimental builds).

    Always unavailable: ``is_supported()`` is False (``UnsupportedBackend``), so ``activate`` returns UNSUPPORTED before ``load``
    is ever reached; ``load`` itself refuses explicitly. It installs no session hook, creates no window and has no path to the
    legacy transport. ``opened``/``closed`` stay 0 (they feed ``count_views``). The framework import is local, like the others.
    """
    from driftkings_gameface import injector

    class QuarantinedBattleBackend(injector.UnsupportedBackend):
        opened = 0
        closed = 0

        def __init__(self):
            injector.UnsupportedBackend.__init__(self, 'own_window')

        def load(self, spec):
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'the legacy Battle Telemetry transport is not packaged in '
                                          'this build (quarantined); no hook and no window were created')

    return QuarantinedBattleBackend()


def build_framework(client, natives_hangar=None, natives_battle=None, collector=None, telemetry_factory=None):
    """Create and wire the framework; separated from ``init`` so it can be unit-tested."""
    from driftkings_gameface import Framework
    from driftkings_gameface.adapters.hangar_plugin import HangarPluginBackend

    def monitor_configure(channel, sink):
        return make_monitor_configure(client, count_views)(channel, sink)

    hangar = HangarPluginBackend(MONITOR_COMPONENT, PLUGIN_URL, monitor_configure,
                                 natives=natives_hangar, collector=collector, interactive=True)
    panel_enabled = bool(BATTLE_VISIBLE_PANEL_ENABLED) and battle_gate_conflict() is None
    topography_enabled = bool(BATTLE_TOPOGRAPHY_PANEL_ENABLED) and battle_gate_conflict() is None
    if topography_enabled:
        # Experimental G4b build: the Topography-only panel takes the single own_window slot (it extends the visible-panel and
        # probe lifecycle); no replay panel, no telemetry backend is constructed.
        from driftkings_gameface.adapters.battle_topography import BattleTopographyPanelBackend
        battle = BattleTopographyPanelBackend(PANEL_COMPONENT, enabled=True, natives=natives_battle, collector=collector,
                                              replay_state=read_replay_state, injector_block=_injector_block)
    elif panel_enabled:
        # Diagnostic build: the visible panel takes the single own_window slot of the probe (it extends the probe
        # lifecycle), so a probe window and a panel window can never coexist; no telemetry backend is constructed.
        from driftkings_gameface.adapters.battle_panel import BattleVisiblePanelBackend
        battle = BattleVisiblePanelBackend(PANEL_COMPONENT, enabled=True, natives=natives_battle, collector=collector,
                                           replay_state=read_replay_state, injector_block=_injector_block)
    elif BATTLE_INPUT_PROBE_ENABLED:
        # Diagnostic build: the probe replaces the telemetry backend on the own_window transport (the telemetry
        # backend is not even constructed, so no telemetry hook can exist).
        from driftkings_gameface.adapters.battle_probe import BattleInputProbeBackend
        battle = BattleInputProbeBackend(PROBE_COMPONENT, enabled=True, natives=natives_battle, collector=collector)
    else:
        # Legacy Battle Telemetry transport. It is imported ONLY here (never at module or function head) because the
        # experimental packages (replay, Topography) do not contain it (Phase 4 / S1 quarantine). If it is not packaged
        # the backend stays unavailable: no hook, no window, no fallback to anything else (fail closed, logged).
        try:
            from driftkings_gameface.adapters.battle_window import BattleWindowBackend
        except ImportError as exc:
            _log.warning('legacy Battle Telemetry transport is not available in this build (%s); the own_window battle backend '
                         'is quarantined: nothing can be activated through it', exc)
            battle = _quarantined_battle_backend()
        else:
            battle = BattleWindowBackend(TELEMETRY_COMPONENT,
                                         make_telemetry_configure(telemetry_factory or default_telemetry_source),
                                         natives=natives_battle, collector=collector)

    def count_views():
        # DGI-owned views only: live System Monitor instances + the open DGI battle window.
        return hangar.live_instances() + max(0, battle.opened - battle.closed)

    framework = Framework(client, allow_unvalidated=ALLOW_UNVALIDATED,
                          backends={'hangar_plugin': hangar, 'own_window': battle}, collector=collector)
    framework.register_view('DgiSystemMonitor', 'dgi.hello_world', 'hangar', 'mods/dgi/hello_world/hangar',
                            transport='hangar_plugin', styles=[BASE_URL + 'monitor.css'],
                            scripts=[BASE_URL + 'monitor.js'])
    framework.register_view('DgiBattleTelemetry', 'dgi.hello_world', 'battle', 'mods/dgi/hello_world/battle',
                            transport='own_window', styles=[BASE_URL + 'telemetry.css'],
                            scripts=[BASE_URL + 'telemetry.js'])
    framework.register_view('DgiBattleInputProbe', 'dgi.hello_world', 'battle', 'mods/dgi/hello_world/probe',
                            transport='own_window')           # intent only; activated solely by the diagnostic build
    if panel_enabled:                                         # never even registered in a normal build (no panel resource exists there)
        framework.register_view(PANEL_VIEW_NAME, 'dgi.hello_world', 'battle', 'mods/dgi/hello_world/panel',
                                transport='own_window')       # intent only; activated solely by the replay bootstrap
    if topography_enabled:                                    # registered only in the experimental Topography variant
        framework.register_view(TOPOGRAPHY_VIEW_NAME, 'dgi.hello_world', 'battle', 'mods/dgi/hello_world/panel',
                                transport='own_window')       # activated by the login flow: session hooks only
    return framework


def start(framework):
    """Activate the components once; returns ``{name: InjectionResult}``.

    The battle component is skipped (no hook, no listener, no window) while the input safety gate
    ``BATTLE_ACTIVATION_ENABLED`` is closed; the hangar System Monitor is never affected.
    """
    if _state['started']:
        return _state['results']
    _state['started'] = True
    _state['mode'] = 'login'
    results = {}
    wanted = [('DgiSystemMonitor', 'hangar')]
    conflict = battle_gate_conflict()
    if conflict:
        _log.error('battle components NOT activated: %s', conflict)
    elif BATTLE_TOPOGRAPHY_PANEL_ENABLED:
        wanted.append((TOPOGRAPHY_VIEW_NAME, 'battle'))
        _log.info('topography panel activation requested (EXPERIMENTAL G4b BUILD): session hooks only; a window is created only '
                  'for a verified Topography Battle session')
    elif BATTLE_VISIBLE_PANEL_ENABLED:
        _log.info('visible battle panel NOT activated by the login flow: only the replay bootstrap may activate it')
    elif BATTLE_INPUT_PROBE_ENABLED:
        wanted.append(('DgiBattleInputProbe', 'battle'))
        _log.info('battle input probe activation requested (DIAGNOSTIC BUILD; observational only; telemetry stays inactive)')
    elif BATTLE_ACTIVATION_ENABLED:
        wanted.append(('DgiBattleTelemetry', 'battle'))
    else:
        _log.info('battle telemetry NOT activated: input safety is unverified (BATTLE_ACTIVATION_ENABLED=False)')
    for name, context in wanted:
        result = framework.activate(name, context)
        results[name] = result
        _log.info('activate %s -> %r', name, result)
    _state['results'] = results
    return results


def _on_account_become_player():
    framework = _state['framework']
    if framework is not None:
        start(framework)


# -- direct replay start (DIAGNOSTIC BUILD ONLY) -----------------------------------------------------------------
# A client started directly with a replay file never logs in, so ``onAccountBecomePlayer`` never fires. The replay is
# a launch-time mode: ``gameplay/machine.py:create()`` picks ``BattleReplayMachine`` when
# ``BattleReplay.g_replayCtrl.getAutoStartFileName()`` is non-empty, and only afterwards (``game.start`` ->
# ``gameplay.start``) is the replay played. Mod ``init()`` runs inside ``game.init`` (``gui_personality.init`` ->
# ``gui.mods.init``) after ``g_replayCtrl`` is created and the services are configured, so it is the earliest
# point before ``Avatar.onBecomePlayer`` -> ``IBattleSessionProvider.start``. The probe only installs its session
# hooks here; its window is still created by the battle session lifecycle, never in ``init()``.
REPLAY_NOT_ENABLED = 'not_enabled'          # probe gate closed (every normal build): nothing at all happens
REPLAY_NOT_REPLAY = 'not_replay'            # normal client start
REPLAY_AMBIGUOUS = 'ambiguous'              # detection unavailable: refused, the mode is never guessed
REPLAY_REFUSED = 'refused'                  # both gates True
REPLAY_SKIPPED = 'already_started'          # components were already started (idempotent)
REPLAY_ACTIVATED = 'activated'
REPLAY_FAILED = 'failed'
REPLAY_TOPOGRAPHY_VARIANT = 'topography_variant'   # the Topography build never activates a Battle component for a replay launch

try:
    _STRING_TYPES = (basestring,)
except NameError:                           # Python 3 (tests only)
    _STRING_TYPES = (str,)


def detect_replay_launch(replay_module=None):
    """``(True|False|None, reason)``; ``None`` means unavailable or ambiguous. The file name is never logged."""
    if replay_module is None:
        try:
            import BattleReplay as replay_module
        except Exception as exc:
            return None, 'BattleReplay module unavailable (%s)' % type(exc).__name__
    controller = getattr(replay_module, 'g_replayCtrl', None)
    if controller is None:
        return None, 'replay controller not created'
    try:
        name = controller.getAutoStartFileName()
    except Exception as exc:
        return None, 'getAutoStartFileName failed (%s)' % type(exc).__name__
    if name is None or name == '':
        return False, 'no autostart replay file'
    if not isinstance(name, _STRING_TYPES):
        return None, 'autostart value has unexpected type %s' % type(name).__name__
    return True, 'autostart replay file present'


def bootstrap_replay_probe(framework, replay_module=None):
    """Activate ONLY the Battle Input Probe when the client was started directly with a replay. One attempt, no retry."""
    if not BATTLE_INPUT_PROBE_ENABLED and not BATTLE_VISIBLE_PANEL_ENABLED and not BATTLE_TOPOGRAPHY_PANEL_ENABLED:
        return REPLAY_NOT_ENABLED
    conflict = battle_gate_conflict()
    if conflict:
        _log.error('replay bootstrap refused: %s', conflict)
        return REPLAY_REFUSED
    if BATTLE_TOPOGRAPHY_PANEL_ENABLED:
        _log.info('replay bootstrap: the Topography variant never activates a Battle component for a replay launch')
        return REPLAY_TOPOGRAPHY_VARIANT
    if _state['started']:
        return REPLAY_SKIPPED
    detected, reason = detect_replay_launch(replay_module)
    if detected is None:
        _log.warning('replay bootstrap refused: %s; replay mode is not guessed (normal login flow unchanged)', reason)
        return REPLAY_AMBIGUOUS
    if not detected:
        _log.info('replay bootstrap: %s; normal login flow', reason)
        return REPLAY_NOT_REPLAY
    _state['started'] = True                       # blocks a second activation (login callbacks, repeated init)
    _state['mode'] = 'replay'
    target = PANEL_VIEW_NAME if BATTLE_VISIBLE_PANEL_ENABLED else PROBE_VIEW_NAME
    if BATTLE_VISIBLE_PANEL_ENABLED:
        _log.info('replay bootstrap: %s; activating only the visible battle panel (no System Monitor, no telemetry)', reason)
    else:
        _log.info('replay bootstrap: %s; activating only the battle input probe (no System Monitor, no telemetry)', reason)
    try:
        result = framework.activate(target, 'battle')
    except Exception:
        _log.exception('replay bootstrap: %s activation raised', target)
        _state['results'] = {}
        return REPLAY_FAILED
    _state['results'] = {target: result}
    _log.info('activate %s -> %r (replay bootstrap)', target, result)
    return REPLAY_ACTIVATED if getattr(result, 'ok', False) else REPLAY_FAILED


def init():
    try:
        from driftkings_gameface.adapters import natives
    except ImportError as exc:
        _log.error('DGI framework package is not installed: %s', exc)
        return
    try:
        client = natives.detect_client_info()
        _state['framework'] = build_framework(client)
        _log.info('DGI example (System Monitor + Battle Telemetry) initialised for %r (EXPERIMENTAL, unvalidated rules allowed)', client)
        from PlayerEvents import g_playerEvents
        g_playerEvents.onAccountBecomePlayer += _on_account_become_player
        _state['subscribed'] = True
    except Exception:
        _log.exception('DGI example initialisation failed')
    framework = _state['framework']
    if framework is not None and (BATTLE_INPUT_PROBE_ENABLED or BATTLE_VISIBLE_PANEL_ENABLED or BATTLE_TOPOGRAPHY_PANEL_ENABLED):
        try:
            _state['replay_outcome'] = bootstrap_replay_probe(framework)
        except Exception:
            _log.exception('replay bootstrap failed')


def fini():
    framework = _state['framework']
    if _state['subscribed']:
        try:
            from PlayerEvents import g_playerEvents
            g_playerEvents.onAccountBecomePlayer -= _on_account_become_player
        except Exception:
            _log.exception('could not unsubscribe from PlayerEvents')
        _state['subscribed'] = False
    if framework is not None:
        try:
            _log.info('DGI example shutdown: %r', framework.shutdown())
        except Exception:
            _log.exception('DGI example shutdown failed')
    _state['framework'] = None
    _state['started'] = False
    _state['mode'] = None
    _state['replay_outcome'] = None
    _state['results'] = {}
