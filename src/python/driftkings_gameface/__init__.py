# -*- coding: utf-8 -*-
"""
Driftkings Gameface Injector (DGI) - framework core.
Importing this package performs no native World of Tanks call and creates no views. Native integration lives in
``driftkings_gameface.adapters`` and imports client modules lazily. The Hangar transport
(``adapters.hangar_plugin``) is the validated route; the Battle window (``adapters.battle_window``) is EXPERIMENTAL.
A transport without a backend reports ``UNSUPPORTED``. See docs/API_DESIGN.md.
"""
from __future__ import absolute_import

from . import bridge, compatibility, diagnostics, injector, lifecycle, registry
from .bridge import BridgeChannel, ViewSink
from .compatibility import ClientInfo, CompatibilityLayer
from .diagnostics import DiagnosticsCollector
from .injector import Backend, BackendResult, InjectionManager, InjectionResult
from .lifecycle import ComponentLifecycle, LifecycleManager
from .registry import ComponentSpec, Registry

__version__ = '0.1.0'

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

    def __init__(self, client, backends=None, collector=None):
        self.diagnostics = collector if collector is not None else DiagnosticsCollector()
        self.registry = Registry(self.diagnostics)
        self.lifecycles = LifecycleManager(self.diagnostics)
        self.compat = CompatibilityLayer(collector=self.diagnostics)
        self.injector = InjectionManager(self.registry, self.lifecycles, self.compat, client, backends, self.diagnostics)
        self._bridges = {}

    def register_view(self, name, owner, context, resource, transport='own_window', **assets):
        """Register a component. Returns ``True`` if new, ``False`` if identical."""
        return self.registry.register(self.registry.build(name, owner, context, resource, transport=transport, **assets))

    def activate(self, name, context):
        return self.injector.activate(name, context)

    def bridge_for(self, name):
        """
        Create (or return) the framework-level bridge channel of a registered component.

        This channel is for custom :class:`injector.Backend` implementations that attach their own sink to it.
        The built-in Hangar and Battle adapters do NOT use it: they create one channel per native view instance
        and hand it to the consumer's ``configure(channel, sink)`` callback. Closed by ``remove_view``/``shutdown``.
        """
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
        if result.status == injector.FAILED:
            return result  # cleanup failed: stay registered and keep the bridge so the removal can be retried
        channel = self._bridges.pop(name, None)
        if channel is not None:
            channel.close()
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
