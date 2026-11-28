# -*- coding: utf-8 -*-
"""
Strict component lifecycle state machine.
``DISPOSED`` means: DGI ran every disposer registered for the component
without error and dropped its own references. It does NOT prove that native
resources (views, windows, DOM nodes, engine handlers) were released; that
can only be observed in a running client.
"""
from __future__ import absolute_import

from . import diagnostics

REGISTERED = 'REGISTERED'
INITIALIZING = 'INITIALIZING'
ACTIVE = 'ACTIVE'
DISPOSING = 'DISPOSING'
DISPOSED = 'DISPOSED'
FAILED = 'FAILED'

STATES = (REGISTERED, INITIALIZING, ACTIVE, DISPOSING, DISPOSED, FAILED)

# Explicit transition table. DISPOSED is terminal: re-activation needs a new
# ComponentLifecycle (the manager creates one on demand).
TRANSITIONS = {
    REGISTERED: frozenset([INITIALIZING, DISPOSING]),
    INITIALIZING: frozenset([ACTIVE, FAILED, DISPOSING]),
    ACTIVE: frozenset([DISPOSING]),
    DISPOSING: frozenset([DISPOSED, FAILED]),
    FAILED: frozenset([DISPOSING]),
    DISPOSED: frozenset(),
}


class LifecycleError(Exception):
    pass


class InvalidTransitionError(LifecycleError):
    pass


class DuplicateActivationError(LifecycleError):
    pass


class ComponentLifecycle(object):
    """Lifecycle record of one component instance."""

    def __init__(self, name, owner, context=None, collector=None):
        self.name = name
        self.owner = owner
        self.context = context
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._state = REGISTERED
        self._disposers = []          # (label, callable), run LIFO
        self.failure = None           # reason of the last FAILED transition
        self.cleanup_errors = []      # (label, error text) of failed disposers
        self.history = [REGISTERED]

    # -- state -----------------------------------------------------------
    @property
    def state(self):
        return self._state

    @property
    def is_active(self):
        return self._state == ACTIVE

    @property
    def is_disposed(self):
        return self._state == DISPOSED

    def _move(self, new_state, operation):
        if new_state not in TRANSITIONS[self._state]:
            message = 'invalid transition %s -> %s' % (self._state, new_state)
            self._diag.warning('lifecycle.' + operation, diagnostics.CATEGORY_STATE, message, component=self.name, context=self.context, state=self._state)
            raise InvalidTransitionError(message)
        self._state = new_state
        self.history.append(new_state)

    # -- activation ------------------------------------------------------
    def begin_initialize(self):
        if self._state in (INITIALIZING, ACTIVE):
            message = 'component %s is already %s' % (self.name, self._state)
            self._diag.warning('lifecycle.begin_initialize', diagnostics.CATEGORY_STATE, message, component=self.name, context=self.context, state=self._state)
            raise DuplicateActivationError(message)
        self._move(INITIALIZING, 'begin_initialize')

    def mark_active(self):
        self._move(ACTIVE, 'mark_active')

    def fail(self, reason):
        """Mark an in-progress initialization as failed (disposers are kept)."""
        self.failure = str(reason)
        self._move(FAILED, 'fail')
        self._diag.error('lifecycle.fail', diagnostics.CATEGORY_BACKEND, self.failure, component=self.name, context=self.context, state=self._state)

    def add_disposer(self, disposer, label=None):
        """Register ``disposer`` (callable, no args). Runs LIFO on dispose."""
        if self._state in (DISPOSING, DISPOSED):
            raise InvalidTransitionError('cannot add disposer in state %s' % self._state)
        if not callable(disposer):
            raise TypeError('disposer must be callable')
        self._disposers.append((label or getattr(disposer, '__name__', 'disposer'), disposer))

    def initialize(self, steps):
        """
        Run ``steps`` in order; each is a callable returning a disposer or ``None``.
        On the first failing step, disposers of the completed steps run (LIFO),
        the state becomes ``FAILED`` and the original error is re-raised.
        """
        self.begin_initialize()
        try:
            for index, step in enumerate(steps):
                disposer = step()
                if disposer is not None:
                    self.add_disposer(disposer, 'step%d' % index)
        except Exception as exc:
            self.failure = '%s: %s' % (type(exc).__name__, exc)
            self._move(FAILED, 'initialize')
            self._diag.error('lifecycle.initialize', diagnostics.CATEGORY_BACKEND, self.failure,
                             component=self.name, context=self.context, state=self._state)
            self._run_disposers('initialize.rollback')
            raise
        self.mark_active()

    # -- disposal --------------------------------------------------------
    def dispose(self):
        """Idempotent disposal. Returns ``True`` if the component is ``DISPOSED``."""
        if self._state == DISPOSED:
            return True
        if self._state != DISPOSING:
            self._move(DISPOSING, 'dispose')
        self._run_disposers('dispose')
        if self.cleanup_errors:
            self._move(FAILED, 'dispose')
            return False
        self._move(DISPOSED, 'dispose')
        return True

    def _run_disposers(self, operation):
        remaining = []
        errors = []
        while self._disposers:
            label, disposer = self._disposers.pop()
            try:
                disposer()
            except Exception as exc:
                text = '%s: %s' % (type(exc).__name__, exc)
                errors.append((label, text))
                remaining.append((label, disposer))
                self._diag.error('lifecycle.' + operation, diagnostics.CATEGORY_CLEANUP, 'disposer %s failed: %s' % (label, text), component=self.name, context=self.context, state=self._state, cleanup='failed')
        # Failed disposers are kept so a later dispose() can retry them.
        remaining.reverse()
        self._disposers.extend(remaining)
        self.cleanup_errors = errors

    # -- callback guard --------------------------------------------------
    def guard(self, callback):
        """
        Wrap ``callback`` so it becomes a no-op once disposal has begun.
        Returns the callback's result while the component is INITIALIZING or
        ACTIVE, and ``None`` afterwards.
        """
        def guarded(*args, **kwargs):
            if self._state in (INITIALIZING, ACTIVE):
                return callback(*args, **kwargs)
            return None
        return guarded


class LifecycleManager(object):
    """Tracks one current :class:`ComponentLifecycle` per component name."""

    def __init__(self, collector=None):
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._items = {}

    def acquire(self, name, owner, context=None):
        """
        Return the live lifecycle for ``name`` or create a fresh one.
        A disposed lifecycle is replaced; any other existing lifecycle must
        belong to the same owner.
        """
        current = self._items.get(name)
        if current is not None and not current.is_disposed:
            if current.owner != owner:
                raise LifecycleError('component %s is tracked for owner %s' % (name, current.owner))
            return current
        item = ComponentLifecycle(name, owner, context, self._diag)
        self._items[name] = item
        return item

    def get(self, name):
        return self._items.get(name)

    def state_of(self, name):
        item = self._items.get(name)
        return None if item is None else item.state

    def states(self):
        return dict((n, i.state) for n, i in self._items.items())

    def dispose(self, name):
        item = self._items.get(name)
        return True if item is None else item.dispose()

    def dispose_all(self):
        """Dispose every tracked component. Returns ``{name: disposed?}``."""
        return dict((n, i.dispose()) for n, i in sorted(self._items.items()))
