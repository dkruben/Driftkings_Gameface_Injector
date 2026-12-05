# -*- coding: utf-8 -*-
"""DGI Hangar Example: a separate consumer mod that shows one Hangar Gameface component.

It uses only the public DGI API (``Framework``, ``HangarPluginBackend``, ``natives.detect_client_info``) and
requires the DGI framework package (net.driftkings.gameface) to be installed. It contains no injection engine
and no dependency on any other mod.

``init`` and ``fini`` are called by the client for ``gui/mods/mod_*.pyc``. Python 2.7 code.
Runtime validation in a real client: PENDING (Stage 4).
"""
import json
import logging

_log = logging.getLogger('DGI/ExampleHangar')
_log.addHandler(logging.NullHandler())

OWNER = 'net.driftkings.gameface.example.hangar'                       # who owns the component (one owner per mod)
COMPONENT = 'DgiExampleHangar'                                         # component name; also the model's `component` value
RESOURCE = 'mods/dgi_example_hangar/hangar'                            # resolves to R.mods.dgi_example_hangar.hangar
BASE_URL = 'coui://gui/gameface/mods/dgi_example_hangar/'
PLUGIN_URL = BASE_URL + 'hangar_plugin.js'                             # the ES module the hangar widget imports

_state = {'framework': None, 'result': None, 'player_events': None}


def make_configure():
    """Return the ``configure(channel, sink)`` hook. DGI calls it once per native view instance."""

    def configure(channel, sink):
        state = {'disposed': False}

        def on_ready(arg=None):
            # JavaScript says the view is listening: acknowledge with this instance's identity.
            if state['disposed']:
                return
            sink.send_ack(json.dumps({'v': 1, 'ack': 'onReady', 'context': 'hangar', 'component': COMPONENT,
                                      'instance_id': channel.instance_id}))
            _log.info('view ready: %s', channel.instance_id)

        def on_ping(args):
            # JavaScript request "ping" -> response. DGI wraps the return value into a 'hangar.response' envelope
            # carrying request_id, instance_id and owner; a stale or malformed request never reaches this function.
            if state['disposed']:
                return None
            return {'message': 'Pong!'}

        channel.register_command('onReady', on_ready)
        channel.register_command('request_ping', on_ping, arg_type='object', required=True)
        channel.publish('example.state', {'component': COMPONENT, 'greeting': 'Hello, Gameface!'})   # initial state

        def dispose():
            # Called by DGI when the view instance goes away. Late callbacks are ignored from now on.
            state['disposed'] = True

        return dispose

    return configure


def build_framework(client, hangar_natives=None, collector=None):
    """Create the framework and register the component (separate from ``init`` so it can be tested)."""
    from driftkings_gameface import Framework
    from driftkings_gameface.adapters.hangar_plugin import HangarPluginBackend

    backend = HangarPluginBackend(COMPONENT, PLUGIN_URL, make_configure(), natives=hangar_natives,
                                  collector=collector, interactive=True)   # interactive=True enables JS requests
    framework = Framework(client, backends={'hangar_plugin': backend}, collector=collector)
    framework.register_view(COMPONENT, OWNER, 'hangar', RESOURCE, transport='hangar_plugin',
                            styles=[BASE_URL + 'example.css'], scripts=[BASE_URL + 'example.js'])
    return framework


def start(framework):
    """Activate once. The result status says whether the native capability exists (ACTIVE, UNSUPPORTED, ...)."""
    if _state['result'] is None:
        _state['result'] = framework.activate(COMPONENT, 'hangar')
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
        _log.exception('DGI Hangar Example failed to initialise')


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
            framework.remove_view(COMPONENT, OWNER)    # owner-scoped removal: deactivates, closes the bridge, unregisters
        except Exception:
            _log.exception('remove_view failed')
        framework.shutdown()                           # disposes whatever is still active
