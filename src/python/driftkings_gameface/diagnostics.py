# -*- coding: utf-8 -*-
"""Structured diagnostics for DGI.

Records are kept in a bounded in-memory buffer. Only WARNING and above are
forwarded to the standard ``logging`` module (logger ``DGI``), so normal
operation stays quiet and no second logging infrastructure exists.

This module has no dependency on the game client or on other DGI modules.
"""
from __future__ import absolute_import

import collections
import logging
import time

_logger = logging.getLogger('DGI')
_logger.addHandler(logging.NullHandler())
# Lifecycle events (instance create/attach/dispose) are a handful of INFO lines per view instance; they are
# forwarded to a dedicated logger so that they reach the client's game.log while ordinary INFO records stay buffered.
_lifecycle_logger = logging.getLogger('DGI.lifecycle')
_lifecycle_logger.addHandler(logging.NullHandler())

# Severity levels (numeric values match the ``logging`` module).
INFO = logging.INFO
WARNING = logging.WARNING
ERROR = logging.ERROR

# Error categories. ``NONE`` is used for informational records.
CATEGORY_NONE = 'none'
CATEGORY_INVALID = 'invalid'              # malformed input / specification
CATEGORY_CONFLICT = 'conflict'            # duplicate registration / ownership clash
CATEGORY_STATE = 'state'                  # invalid lifecycle transition
CATEGORY_COMPAT = 'compat'                # refused by the compatibility layer
CATEGORY_UNSUPPORTED = 'unsupported'      # no verified native mechanism / backend
CATEGORY_BACKEND = 'backend'              # backend raised or reported failure
CATEGORY_CLEANUP = 'cleanup'              # a disposer failed
CATEGORY_BRIDGE = 'bridge'                # payload / command problem

CATEGORIES = frozenset([
    CATEGORY_NONE, CATEGORY_INVALID, CATEGORY_CONFLICT, CATEGORY_STATE,
    CATEGORY_COMPAT, CATEGORY_UNSUPPORTED, CATEGORY_BACKEND,
    CATEGORY_CLEANUP, CATEGORY_BRIDGE,
])

DEFAULT_CAPACITY = 500


class Diagnostic(object):
    """One immutable diagnostic record."""

    __slots__ = ('timestamp', 'level', 'component', 'context', 'state', 'operation', 'category', 'compatibility', 'cleanup', 'message')

    def __init__(self, level, component, operation, category, message,
                 context=None, state=None, compatibility=None, cleanup=None):
        self.timestamp = time.time()
        self.level = level
        self.component = component
        self.context = context
        self.state = state
        self.operation = operation
        self.category = category
        self.compatibility = compatibility
        self.cleanup = cleanup
        self.message = message

    def as_dict(self):
        return dict((name, getattr(self, name)) for name in self.__slots__)

    def __repr__(self):
        return 'Diagnostic(%s/%s %s component=%s: %s)' % (
            logging.getLevelName(self.level), self.category, self.operation,
            self.component, self.message)


class DiagnosticsCollector(object):
    """Bounded buffer of :class:`Diagnostic` records."""

    def __init__(self, capacity=DEFAULT_CAPACITY, logger=None):
        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        self._records = collections.deque(maxlen=capacity)
        self._logger = logger if logger is not None else _logger
        self.dropped = 0
        self._capacity = capacity

    def record(self, level, operation, category, message, component=None,
               context=None, state=None, compatibility=None, cleanup=None):
        if category not in CATEGORIES:
            raise ValueError('unknown diagnostic category: %r' % (category,))
        if len(self._records) == self._capacity:
            self.dropped += 1
        item = Diagnostic(level, component, operation, category, message, context=context, state=state, compatibility=compatibility, cleanup=cleanup)
        self._records.append(item)
        if level >= WARNING:
            self._logger.log(level, '[%s] %s component=%s: %s', category, operation, component, message)
        return item

    def info(self, operation, message, **kwargs):
        return self.record(INFO, operation, kwargs.pop('category', CATEGORY_NONE), message, **kwargs)

    def lifecycle(self, operation, message, **kwargs):
        """INFO record that is ALSO forwarded to the ``DGI.lifecycle`` logger (bounded: one call per lifecycle step)."""
        item = self.info(operation, message, **kwargs)
        _lifecycle_logger.info('[lifecycle] %s %s', operation, message)
        return item

    def warning(self, operation, category, message, **kwargs):
        return self.record(WARNING, operation, category, message, **kwargs)

    def error(self, operation, category, message, **kwargs):
        return self.record(ERROR, operation, category, message, **kwargs)

    def records(self, component=None, category=None, min_level=None):
        result = []
        for item in self._records:
            if component is not None and item.component != component:
                continue
            if category is not None and item.category != category:
                continue
            if min_level is not None and item.level < min_level:
                continue
            result.append(item)
        return result

    def count(self, category=None):
        return len(self.records(category=category))

    def clear(self):
        self._records.clear()
        self.dropped = 0

    def __len__(self):
        return len(self._records)


_default = DiagnosticsCollector()


def default_collector():
    """Process-wide collector used when none is injected."""
    return _default
