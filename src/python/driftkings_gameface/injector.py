# -*- coding: utf-8 -*-
"""
Injection Manager: orchestration of component activation through transport backends.
The manager itself holds no native code; the native backends live in ``adapters`` (``hangar_plugin`` is the
validated route, ``battle_window`` is experimental). A transport without a backend defaults to
:class:`UnsupportedBackend`, which returns ``UNSUPPORTED``. An ``ACTIVE`` result means "a backend reported
success", never "DGI verified that code runs inside a Gameface document". There is no fallback to any other
backend when a transport is unavailable.
"""
from __future__ import absolute_import

from . import compatibility, diagnostics, lifecycle, registry

# Result statuses.
ACTIVE = 'ACTIVE'                    # backend reported OK
ALREADY_ACTIVE = 'ALREADY_ACTIVE'    # duplicate activation prevented
UNSUPPORTED = 'UNSUPPORTED'          # no usable backend for the transport
REFUSED = 'REFUSED'                  # compatibility layer disabled the capability
INVALID = 'INVALID'                  # unknown component, wrong context or bad asset order
FAILED = 'FAILED'                    # backend raised or reported failure
INACTIVE = 'INACTIVE'                # deactivate(): nothing was active

# Backend load outcomes.
BACKEND_OK = 'OK'
BACKEND_UNSUPPORTED = 'UNSUPPORTED'
BACKEND_FAILED = 'FAILED'


class BackendResult(object):
    def __init__(self, status, detail='', disposer=None):
        if status not in (BACKEND_OK, BACKEND_UNSUPPORTED, BACKEND_FAILED):
            raise ValueError('invalid backend status: %r' % (status,))
        self.status = status
        self.detail = detail
        self.disposer = disposer   # optional callable run on deactivate


class Backend(object):
    """Interface of a transport backend (implemented later by native adapters)."""

    transport = None

    def is_supported(self):
        """Cheap preflight; ``False`` means ``load`` must not be attempted."""
        return True

    def load(self, spec):
        """Start ``spec``; return a :class:`BackendResult`."""
        raise NotImplementedError


class UnsupportedBackend(Backend):
    """Safe default: refuses explicitly."""

    def __init__(self, transport):
        self.transport = transport

    def is_supported(self):
        return False

    def load(self, spec):
        return BackendResult(BACKEND_UNSUPPORTED, 'no verified native backend for transport %s' % self.transport)


class InjectionResult(object):
    def __init__(self, status, name, reason='', transport=None):
        self.status = status
        self.name = name
        self.reason = reason
        self.transport = transport

    @property
    def ok(self):
        return self.status in (ACTIVE, ALREADY_ACTIVE)

    def __repr__(self):
        return 'InjectionResult(%s %s%s)' % (
            self.status, self.name, (': ' + self.reason) if self.reason else '')


def check_asset_order(spec):
    """
    Validate the ``requires`` graph of ``spec``.
    Every prerequisite must be a declared script/module/style, must appear
    EARLIER in the same list as the asset that needs it, and the graph is
    acyclic by construction of that rule. Returns ``None`` or an error string.
    """
    groups = {}
    for kind, items in (('styles', spec.styles), ('scripts', spec.scripts), ('modules', spec.modules)):
        for index, url in enumerate(items):
            groups[url] = (kind, index)
    for asset, deps in spec.requires:
        if asset not in groups:
            return 'requires references undeclared asset: %s' % asset
        for dep in deps:
            if dep not in groups:
                return 'asset %s requires undeclared asset: %s' % (asset, dep)
            if dep == asset:
                return 'asset requires itself: %s' % asset
            if groups[dep][0] != groups[asset][0]:
                return 'asset %s and its prerequisite %s are in different lists' % (asset, dep)
            if groups[dep][1] > groups[asset][1]:
                return 'prerequisite %s is ordered after %s' % (dep, asset)
    return None


_TRANSPORT_CAPABILITY = {
    'own_window': compatibility.CAP_OWN_WINDOW,
    'hangar_plugin': compatibility.CAP_HANGAR_PLUGIN,
}


class InjectionManager(object):
    def __init__(self, reg, lifecycles, compat, client, backends=None, collector=None):
        self._registry = reg
        self._lifecycles = lifecycles
        self._compat = compat
        self._client = client
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._backends = dict((t, UnsupportedBackend(t)) for t in registry.TRANSPORTS)
        for transport, backend in (backends or {}).items():
            self.set_backend(transport, backend)

    def set_backend(self, transport, backend):
        if transport not in registry.TRANSPORTS:
            raise ValueError('unknown transport: %r' % (transport,))
        if not isinstance(backend, Backend):
            raise TypeError('backend must derive from Backend')
        self._backends[transport] = backend

    def activate(self, name, context):
        """Activate registered component ``name`` in explicit ``context``."""
        spec = self._registry.find(name)
        if spec is None:
            return self._result(INVALID, name, 'component not registered', None, diagnostics.CATEGORY_INVALID, context)
        if context != spec.context:
            return self._result(INVALID, name, 'context %r does not match registered %r' % (context, spec.context), spec.transport, diagnostics.CATEGORY_INVALID, context)
        order_error = check_asset_order(spec)
        if order_error is not None:
            return self._result(INVALID, name, order_error, spec.transport, diagnostics.CATEGORY_INVALID, context)
        current = self._lifecycles.get(name)
        if current is not None and current.state in (lifecycle.INITIALIZING, lifecycle.ACTIVE):
            return InjectionResult(ALREADY_ACTIVE, name, 'already %s' % current.state, spec.transport)
        decision = self._compat.evaluate(_TRANSPORT_CAPABILITY[spec.transport], self._client)
        if not decision.enabled:
            return self._result(REFUSED, name, ', '.join(decision.reasons), spec.transport, diagnostics.CATEGORY_COMPAT, context, compatibility=compatibility.DISABLED)
        backend = self._backends[spec.transport]
        try:
            supported = backend.is_supported()
        except Exception as exc:
            return self._result(FAILED, name, '%s: %s' % (type(exc).__name__, exc), spec.transport, diagnostics.CATEGORY_BACKEND, context)
        if not supported:
            return self._result(UNSUPPORTED, name, 'no verified native backend for transport %s' % spec.transport, spec.transport, diagnostics.CATEGORY_UNSUPPORTED, context)
        if current is not None and current.state == lifecycle.FAILED:
            if not current.dispose():
                return self._result(FAILED, name, 'previous failure could not be cleaned up: %s' % (current.cleanup_errors,), spec.transport, diagnostics.CATEGORY_CLEANUP, context)
        item = self._lifecycles.acquire(name, spec.owner, context)
        holder = {}

        def step():
            outcome = backend.load(spec)
            holder['outcome'] = outcome
            if outcome.status != BACKEND_OK:
                raise _BackendRefused(outcome.status, outcome.detail)
            return outcome.disposer
        try:
            item.initialize([step])
        except _BackendRefused as exc:
            # Preflight-style refusal by the backend: nothing was started.
            status = UNSUPPORTED if exc.status == BACKEND_UNSUPPORTED else FAILED
            category = (diagnostics.CATEGORY_UNSUPPORTED if status == UNSUPPORTED else diagnostics.CATEGORY_BACKEND)
            return self._result(status, name, exc.detail, spec.transport, category, context)
        except Exception as exc:
            return self._result(FAILED, name, '%s: %s' % (type(exc).__name__, exc), spec.transport, diagnostics.CATEGORY_BACKEND, context)
        self._diag.info('injector.activate', 'backend reported OK (not verified in Gameface)', component=name, context=context, state=item.state, compatibility=compatibility.ENABLED)
        return InjectionResult(ACTIVE, name, '', spec.transport)

    def deactivate(self, name):
        item = self._lifecycles.get(name)
        if item is None or item.is_disposed:
            return InjectionResult(INACTIVE, name, 'not active')
        disposed = item.dispose()
        if disposed:
            return InjectionResult(INACTIVE, name, 'disposed')
        return InjectionResult(FAILED, name, 'cleanup failed: %s' % (item.cleanup_errors,))

    def status(self, name):
        return self._lifecycles.state_of(name)

    def _result(self, status, name, reason, transport, category, context, compatibility=None):
        self._diag.warning('injector.activate', category, reason, component=name, context=context, compatibility=compatibility)
        return InjectionResult(status, name, reason, transport)


class _BackendRefused(Exception):
    def __init__(self, status, detail):
        Exception.__init__(self, detail)
        self.status = status
        self.detail = detail
