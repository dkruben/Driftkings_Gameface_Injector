# -*- coding: utf-8 -*-
"""
Engine-independent Python <-> JavaScript communication contract.
The bridge knows nothing about ``frameworks.wulf``. A future native adapter
provides a :class:`ViewSink` that writes the serialized envelope into a
ViewModel string property and forwards JS command invocations to
:meth:`BridgeChannel.handle_command`. Nothing here proves that a payload
reached a real Gameface view; ``PUBLISHED`` only means the sink accepted it.
Envelope (JSON): ``{"v": 1, "seq": <int>, "type": <str>, "data": <json>}``.
"""
from __future__ import absolute_import

import json
import re

from . import diagnostics
from .registry import string_types

PROTOCOL_VERSION = 1
DEFAULT_MAX_PAYLOAD_BYTES = 64 * 1024
MAX_PENDING_TYPES = 32

# Channel states.
DETACHED = 'detached'    # no sink
ATTACHED = 'attached'    # sink present, JS side not ready yet
READY = 'ready'          # JS signalled ready; publication allowed
CLOSED = 'closed'        # terminal
# publish() outcomes.
PUBLISHED = 'published'
DUPLICATE = 'duplicate'      # identical to the last published payload of that type
BUFFERED = 'buffered'        # waiting for a sink / the JS ready signal
REJECTED = 'rejected'        # invalid payload; nothing sent or buffered
CLOSED_RESULT = 'closed'
_TYPE_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_.]{0,63}$')
_COMMAND_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
_JSON_TYPES = {
    'string': string_types,
    'bool': (bool,),
    'number': (int, float),
    'object': (dict,),
    'array': (list,),
    'null': (type(None),),
}
try:  # Python 2 ``long``
    _JSON_TYPES['number'] = (int, long, float)  # noqa: F821
except NameError:  # pragma: no cover
    pass


class BridgeError(Exception):
    pass


class ViewSink(object):
    """Interface implemented by native adapters (and by test doubles)."""

    def is_available(self):
        raise NotImplementedError

    def send(self, text):
        """Deliver the serialized envelope. May raise; the bridge reports it."""
        raise NotImplementedError


def _matches(value, type_name):
    if type_name == 'number' and isinstance(value, bool):
        return False
    return isinstance(value, _JSON_TYPES[type_name])


class CommandSpec(object):
    """
    A command and its argument contract.
    ``arg_type`` is one of ``None`` (no argument allowed), ``'string'``,
    ``'bool'``, ``'number'``, ``'object'``, ``'array'``; ``validator`` is an
    optional extra callable returning truthy for acceptable arguments.
    """

    def __init__(self, name, handler, arg_type=None, validator=None, required=False):
        if not _COMMAND_RE.match(name):
            raise BridgeError('invalid command name: %r' % (name,))
        if arg_type is not None and arg_type not in _JSON_TYPES:
            raise BridgeError('invalid arg_type: %r' % (arg_type,))
        if not callable(handler):
            raise BridgeError('handler must be callable')
        self.name = name
        self.handler = handler
        self.arg_type = arg_type
        self.validator = validator
        self.required = required


class CommandResult(object):
    def __init__(self, ok, reason=None, value=None):
        self.ok = ok
        self.reason = reason
        self.value = value

    def __repr__(self):
        return 'CommandResult(ok=%s reason=%s)' % (self.ok, self.reason)


class BridgeChannel(object):
    """One bridge per component."""

    def __init__(self, component, max_payload_bytes=DEFAULT_MAX_PAYLOAD_BYTES, collector=None, require_js_ready=True):
        # require_js_ready=False lets publication start as soon as a sink is attached
        # (state READY without the JS handshake); the default keeps the Phase 1A behaviour.
        self._require_js_ready = require_js_ready
        self.component = component
        self.max_payload_bytes = max_payload_bytes
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._sink = None
        self._state = DETACHED
        self._js_ready = False
        self._commands = {}
        self._seq = 0
        self._last_sent = {}      # type -> serialized body of last published payload
        self._pending = {}        # type -> serialized body awaiting delivery (latest wins)
        self.send_errors = 0

    @property
    def state(self):
        return self._state

    @property
    def sequence(self):
        return self._seq

    # -- sink / state ----------------------------------------------------
    def attach(self, sink):
        if self._state == CLOSED:
            raise BridgeError('channel is closed')
        self._sink = sink
        self._state = READY if (self._js_ready or not self._require_js_ready) else ATTACHED
        self._flush()

    def detach(self):
        """Drop the sink (e.g. view destroyed). Pending payloads are kept."""
        if self._state == CLOSED:
            return
        self._sink = None
        self._js_ready = False
        self._state = DETACHED

    def mark_js_ready(self):
        if self._state == CLOSED:
            return
        self._js_ready = True
        if self._sink is not None:
            self._state = READY
            self._flush()

    def close(self):
        """Terminal: drops sink, commands and buffers. Idempotent."""
        self._state = CLOSED
        self._sink = None
        self._commands.clear()
        self._pending.clear()
        self._last_sent.clear()

    # -- Python -> JS ----------------------------------------------------
    def publish(self, ptype, data):
        """Serialize and publish ``data``; returns one of the outcome constants."""
        if self._state == CLOSED:
            return CLOSED_RESULT
        body = self._encode_body(ptype, data)
        if body is None:
            return REJECTED
        if self._last_sent.get(ptype) == body and ptype not in self._pending:
            return DUPLICATE
        if self._state != READY or not self._sink_available():
            if ptype not in self._pending and len(self._pending) >= MAX_PENDING_TYPES:
                self._reject('pending buffer full (%d types)' % MAX_PENDING_TYPES)
                return REJECTED
            self._pending[ptype] = body
            return BUFFERED
        return PUBLISHED if self._send(ptype, body) else BUFFERED

    def _encode_body(self, ptype, data):
        if not isinstance(ptype, string_types) or not _TYPE_RE.match(ptype):
            self._reject('invalid payload type: %r' % (ptype,))
            return None
        try:
            body = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
        except (TypeError, ValueError, OverflowError, RuntimeError) as exc:
            self._reject('payload not JSON serializable: %s' % exc)
            return None
        if len(self._envelope(ptype, body).encode('utf-8')) > self.max_payload_bytes:
            self._reject('payload larger than %d bytes' % self.max_payload_bytes)
            return None
        return body

    def _sink_available(self):
        if self._sink is None:
            return False
        try:
            return bool(self._sink.is_available())
        except Exception:
            return False

    def _envelope(self, ptype, body):
        return '{"v":%d,"seq":%d,"type":%s,"data":%s}' % (
            PROTOCOL_VERSION, self._seq + 1, json.dumps(ptype), body)

    def _send(self, ptype, body):
        text = self._envelope(ptype, body)
        self._seq += 1
        try:
            self._sink.send(text)
        except Exception as exc:
            self._seq -= 1
            self.send_errors += 1
            self._pending[ptype] = body
            self._diag.warning('bridge.send', diagnostics.CATEGORY_BRIDGE, 'sink failed: %s: %s' % (type(exc).__name__, exc), component=self.component)
            return False
        self._pending.pop(ptype, None)
        self._last_sent[ptype] = body
        return True

    def _flush(self):
        if self._state != READY or not self._sink_available():
            return
        for ptype in sorted(self._pending):
            if self._last_sent.get(ptype) == self._pending[ptype]:
                del self._pending[ptype]
                continue
            if len(self._envelope(ptype, self._pending[ptype]).encode('utf-8')) > self.max_payload_bytes:
                del self._pending[ptype]
                self._reject('buffered envelope exceeds limit at delivery')
                continue
            if not self._send(ptype, self._pending[ptype]):
                break

    # -- JS -> Python ----------------------------------------------------
    def register_command(self, name, handler, arg_type=None, validator=None, required=False):
        if self._state == CLOSED:
            raise BridgeError('channel is closed')
        if name in self._commands:
            raise BridgeError('command already registered: %s' % name)
        self._commands[name] = CommandSpec(name, handler, arg_type, validator, required)

    def handle_command(self, name, arg=None):
        """Entry point for JS-originated commands. Never raises into the caller."""
        if self._state == CLOSED:
            return CommandResult(False, 'closed')
        spec = self._commands.get(name)
        if spec is None:
            self._reject('unknown command: %r' % (name,))
            return CommandResult(False, 'unknown_command')
        if arg is None:
            if spec.required:
                self._reject('command %s requires an argument' % name)
                return CommandResult(False, 'missing_argument')
        else:
            if spec.arg_type is None:
                self._reject('command %s takes no argument' % name)
                return CommandResult(False, 'unexpected_argument')
            if not _matches(arg, spec.arg_type):
                self._reject('command %s expects %s' % (name, spec.arg_type))
                return CommandResult(False, 'bad_argument_type')
        try:
            if arg is not None and spec.validator is not None and not spec.validator(arg):
                self._reject('command %s argument rejected by validator' % name)
                return CommandResult(False, 'argument_rejected')
            value = spec.handler() if arg is None else spec.handler(arg)
        except Exception as exc:
            self._diag.error('bridge.command', diagnostics.CATEGORY_BRIDGE, 'handler %s raised %s: %s' % (name, type(exc).__name__, exc), component=self.component)
            return CommandResult(False, 'handler_error')
        return CommandResult(True, None, value)

    def _reject(self, message):
        self._diag.warning('bridge.reject', diagnostics.CATEGORY_BRIDGE, message, component=self.component)
