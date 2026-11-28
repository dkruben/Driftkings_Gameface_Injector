# -*- coding: utf-8 -*-
"""
Driftkings Gameface Injector (DGI) - engine-independent core.
Importing this package performs no native World of Tanks call and creates no
views. DGI is NOT yet a functional injector: no native backend exists, every
transport reports ``UNSUPPORTED`` until an adapter is written and validated in
a client. See docs/API_DESIGN.md.
"""
from __future__ import absolute_import

from . import bridge, compatibility, diagnostics, injector, lifecycle, registry
from .bridge import BridgeChannel, ViewSink
from .compatibility import ClientInfo, CompatibilityLayer
from .diagnostics import DiagnosticsCollector
from .injector import Backend, BackendResult, InjectionManager, InjectionResult
from .lifecycle import ComponentLifecycle, LifecycleManager
from .registry import ComponentSpec, Registry

__version__ = '0.1.0.dev0'

__all__ = [
    '__version__', 'Framework',
    'Registry', 'ComponentSpec', 'LifecycleManager', 'ComponentLifecycle',
    'InjectionManager', 'InjectionResult', 'Backend', 'BackendResult',
    'BridgeChannel', 'ViewSink', 'CompatibilityLayer', 'ClientInfo',
    'DiagnosticsCollector',
    'bridge', 'compatibility', 'diagnostics', 'injector', 'lifecycle', 'registry',
]


class Framework(object):
    """Facade wiring the core modules together. No global state, no native calls."""

    def __init__(self, client, allow_unvalidated=False, backends=None, collector=None):
        self.diagnostics = collector if collector is not None else DiagnosticsCollector()
        self.registry = Registry(self.diagnostics)
        self.lifecycles = LifecycleManager(self.diagnostics)
        self.compat = CompatibilityLayer(allow_unvalidated=allow_unvalidated, collector=self.diagnostics)
        self.injector = InjectionManager(self.registry, self.lifecycles, self.compat, client, backends, self.diagnostics)
        self._bridges = {}

    def register_view(self, name, owner, context, resource, transport='own_window', **assets):
        """Register a component. Returns ``True`` if new, ``False`` if identical."""
        return self.registry.register(self.registry.build(name, owner, context, resource, transport=transport, **assets))

    def activate(self, name, context):
        return self.injector.activate(name, context)

    def bridge_for(self, name):
        """Create (or return) the bridge channel of a registered component."""
        self.registry.get(name)
        channel = self._bridges.get(name)
        if channel is None:
            channel = self._bridges[name] = BridgeChannel(name, collector=self.diagnostics)
        return channel

    def remove_view(self, name, owner):
        """Deactivate, close the bridge and unregister ``name`` (owner only)."""
        spec = self.registry.get(name)
        if spec.owner != owner:
            # Let the registry raise and record the ownership failure.
            self.registry.unregister(name, owner)
        result = self.injector.deactivate(name)
        channel = self._bridges.pop(name, None)
        if channel is not None:
            channel.close()
        if result.status == injector.FAILED:
            return result  # keep registered so cleanup can be retried
        self.registry.unregister(name, owner)
        return result

    def get_status(self, name):
        """Lifecycle state name, or ``None`` if never activated."""
        return self.injector.status(name)

    def shutdown(self):
        for channel in self._bridges.values():
            channel.close()
        self._bridges.clear()
        return self.lifecycles.dispose_all()
