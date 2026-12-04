"""Opt-in Hangar requests dispatched through the per-view command registry."""
from __future__ import absolute_import

import json
import re

from .. import bridge
from ..registry import string_types

_TOKEN = re.compile(r'\A[A-Za-z0-9_-]{1,64}\Z')
_OPERATION = re.compile(r'\A[A-Za-z][A-Za-z0-9_]{0,55}\Z')


def _reject_constant(value):
    raise ValueError('non-JSON constant')


def register(channel, owner, instance_id, is_live, diagnostics):
    def trace(stage, **fields):
        if is_live():
            details = ' '.join('%s=%s' % item for item in sorted(fields.items()))
            diagnostics.lifecycle('hangar.request.' + stage, 'id=%s %s' % (instance_id, details),
                                  component=channel.component, context='hangar')

    def adapt(value):
        trace('received', argument_type=type(value).__name__)
        if value is None or isinstance(value, dict):
            return value
        # Native consumers use get(); the native extension owns the concrete map type.
        getter = getattr(value, 'get', None)
        if not callable(getter):
            return value
        try:
            return {'request': getter('request')}
        except Exception:
            return {}

    def respond(request_id, error=None, value=None):
        if not is_live():
            return
        data = {'request_id': request_id, 'instance_id': instance_id, 'owner': owner, 'ok': error is None}
        if error is None:
            data['value'] = value
        else:
            data['error'] = error
        outcome = channel.publish('hangar.response', data)
        trace('response', request_id=request_id, outcome=outcome, error=error)
        if outcome == bridge.REJECTED and error is None:
            respond(request_id, 'invalid_response')

    def dispatch(argument):
        if not is_live():
            return
        raw = argument.get('request')
        if set(argument) != {'request'} or not isinstance(raw, string_types):
            respond(None, 'invalid_request_map')
            return
        try:
            wire = raw if isinstance(raw, bytes) else raw.encode('utf-8')
            if len(wire) > channel.max_payload_bytes:
                respond(None, 'request_too_large')
                return
            request = json.loads(wire.decode('utf-8'), parse_constant=_reject_constant)
        except (ValueError, OverflowError, RuntimeError):
            respond(None, 'invalid_json')
            return
        if not isinstance(request, dict):
            respond(None, 'invalid_request')
            return
        request_id = request.get('request_id')
        if not isinstance(request_id, string_types) or not _TOKEN.match(request_id):
            respond(None, 'invalid_request_id')
            return
        if request.get('instance_id') != instance_id:
            respond(request_id, 'stale_instance')
            return
        operation, args = request.get('operation'), request.get('args')
        if (set(request) != {'request_id', 'instance_id', 'operation', 'args'} or
                not isinstance(operation, string_types) or not _OPERATION.match(operation) or
                not isinstance(args, dict)):
            respond(request_id, 'invalid_request')
            return
        result = channel.handle_command('request_' + operation, args)
        trace('route', request_id=request_id, operation=operation, outcome=result.reason or 'ok')
        respond(request_id, result.reason, result.value)

    channel.register_command('onRequest', dispatch, arg_type='object', required=True)
    return adapt
