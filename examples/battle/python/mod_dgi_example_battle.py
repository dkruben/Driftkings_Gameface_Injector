# -*- coding: utf-8 -*-
"""DGI Battle Example: a separate consumer mod that shows a small static Gameface window in a battle.

EXPERIMENTAL. It uses the generic Battle backend of DGI (``BattleWindowBackend``), which opens an OWNED Gameface
window once per battle and destroys it when the battle ends. Whether that window is displayed and leaves mouse and
keyboard input to the game has NOT been validated in a real client (Stage 4). This mod reads no gameplay data,
polls nothing and sends nothing to the server. It requires the DGI framework package (net.driftkings.gameface).

``init`` and ``fini`` are called by the client for ``gui/mods/mod_*.pyc``. Python 2.7 code.
"""
import json
import logging

_log = logging.getLogger('DGI/ExampleBattle')
_log.addHandler(logging.NullHandler())

OWNER = 'net.driftkings.gameface.example.battle'
COMPONENT = 'DgiExampleBattle'
RESOURCE = 'mods/dgi_example_battle/battle'                   # resolves to R.mods.dgi_example_battle.battle

_state = {'framework': None, 'result': None, 'player_events': None}


def make_configure():
    """Optional bridge: ``configure(channel, sink)`` is called once per battle window. Omit it for a static window."""

    def configure(channel, sink):
        state = {'disposed': False}

        def on_ready(arg=None):
            if state['disposed']:
                return
            sink.send_ack(json.dumps({'v': 1, 'ack': 'onReady', 'context': 'battle', 'component': COMPONENT,
                                      'instance_id': channel.instance_id}))

        channel.register_command('onReady', on_ready)
        channel.publish('example.state', {'component': COMPONENT, 'status': 'active'})

        def dispose():
            state['disposed'] = True        # battle exit / shutdown: callbacks in flight become no-ops

        return dispose

    return configure


def build_framework(client, battle_natives=None, collector=None):
    from driftkings_gameface import Framework
    from driftkings_gameface.adapters.battle_window import BattleWindowBackend

    backend = BattleWindowBackend(COMPONENT, configure=make_configure(), natives=battle_natives, collector=collector)
    framework = Framework(client, backends={'own_window': backend}, collector=collector)
    framework.register_view(COMPONENT, OWNER, 'battle', RESOURCE, transport='own_window')
    return framework


def start(framework):
    """Activate once. Activation only installs battle-session hooks; the window itself is requested later, by DGI,
    when a battle starts and the battle application is initialized. UNSUPPORTED means a native API is missing."""
    if _state['result'] is None:
        _state['result'] = framework.activate(COMPONENT, 'battle')
        _log.info('activate %s -> %r', COMPONENT, _state['result'])
    return _state['result']


def _on_account_become_player():
    framework = _state['framework']
    if framework is not None:
        start(framework)


def init():
    try:
        from driftkings_gameface.adapters import natives
    except ImportError as exc:
        _log.error('DGI framework package is not installed: %s', exc)
        return
    try:
        client = natives.detect_client_info()
        _state['framework'] = build_framework(client)
        from PlayerEvents import g_playerEvents
        g_playerEvents.onAccountBecomePlayer += _on_account_become_player
        _state['player_events'] = g_playerEvents
    except Exception:
        _log.exception('DGI Battle Example failed to initialise')


def fini():
    events, _state['player_events'] = _state['player_events'], None
    if events is not None:
        try:
            events.onAccountBecomePlayer -= _on_account_become_player
        except Exception:
            _log.exception('could not unsubscribe from onAccountBecomePlayer')
    framework, _state['framework'] = _state['framework'], None
    _state['result'] = None
    if framework is not None:
        try:
            framework.remove_view(COMPONENT, OWNER)    # deactivates (unhooks the session events, destroys any window)
        except Exception:
            _log.exception('remove_view failed')
        framework.shutdown()
