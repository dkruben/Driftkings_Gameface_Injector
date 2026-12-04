# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: 147e1a1b4a6936002649349bdb44101a2230b2914ee32d225ce0d10b3ab6e7a8
"""Hangar transport: a native user-missions plugin (``hangar_plugin``).

Mechanism (source-verified in CT 2.4.2 and EU 2.4.1 Python, JS side read in CT #996 packages):

* ``gui.shared.system_factory.registerUserMissionPlugins([cls])`` is the client's own
  extension point; ``MissionsContainerService._collectPlugins`` gathers the classes on every
  ``LOBBY_VIEW_LOADING`` and calls ``startListening()``.
* ``UserMissionsPresenter._getChildComponents`` returns the *visible* plugins; the base
  ``ViewComponent._onLoading`` constructs ``cls()`` for each and attaches it as a child view
  of the hangar view (``setChildView(alias, child)``); ``_addPlugin`` then publishes
  ``{url, dependencies}`` in the ``plugins`` map of the widget model.
* The hangar bundle ``loadPlugin(url)`` imports ``url`` as an ES module and calls
  ``default.plugin()``; ``init`` result is rendered, ``destroy`` runs when the entry disappears.

Limits (documented, not hidden): the client offers no unregister call, so the class stays
registered for the process lifetime and DGI only toggles ``isPluginEnabled`` and the
container visibility; the widget (and thus the plugin) exists only while the native
user-missions widget is mounted in the hangar.
"""
from __future__ import absolute_import
from .. import diagnostics, injector
from . import instance, native_resources, natives as natives_mod, wulf_model
_plugin_classes = {}

class HangarPluginBackend(injector.Backend):
    transport = 'hangar_plugin'

    def __init__(self, component, plugin_url, configure, natives=None, collector=None, interactive=False):
        self._component = component
        self._interactive = interactive
        self._owner = None
        self._plugin_url = plugin_url
        self._configure = configure
        self._natives = natives
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._instances = {}
        self._cls = None
        self._alias = None
        self.disposed_instances = 0
        return

    def is_supported(self):
        return True

    def load(self, spec):
        try:
            nat = self._natives if self._natives is not None else natives_mod.load_hangar()
        except ImportError as exc:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'hangar user-missions API unavailable: %s' % exc)

        missing = nat.missing('ViewModel', 'R', 'ViewComponent', 'IUserMissionPlugin', 'registerUserMissionPlugins')
        if missing:
            return injector.BackendResult(injector.BACKEND_UNSUPPORTED, 'missing natives: %s' % missing)
        else:
            try:
                alias = native_resources.resolve_resource(spec.resource, nat.R)
            except native_resources.ResourceError as exc:
                return injector.BackendResult(injector.BACKEND_FAILED, 'resource: %s' % exc)

            cls = _plugin_classes.get(alias)
            if cls is not None and (cls._owner != spec.owner or cls._interactive != self._interactive or
                                    cls._backend not in (None, self) or
                                    cls._component != self._component or cls.getPathToResource() != self._plugin_url):
                return injector.BackendResult(injector.BACKEND_FAILED, 'Hangar alias already owned')
            self._owner = spec.owner
            if cls is None:
                cls = self._build_class(nat, alias)
                nat.registerUserMissionPlugins([cls])
                _plugin_classes[alias] = cls
            cls._backend = self
            cls._enabled = True
            self._cls, self._alias = cls, alias
            self._sync_visibility(nat, True)
            return injector.BackendResult(injector.BACKEND_OK, 'plugin registered', disposer=(lambda : self._unload(nat)))

    def _build_class(self, nat, alias):
        extra = ('onRequest',) if self._interactive else ()
        model_class = wulf_model.payload_model_class(nat.ViewModel, self._component, extra)
        owner, interactive, component = self._owner, self._interactive, self._component
        url = self._plugin_url

        class DgiHangarPlugin(nat.ViewComponent, nat.IUserMissionPlugin):
            _backend = None
            _enabled = False
            _collected = False
            _owner, _interactive, _component = owner, interactive, component

            def __init__(self):
                super(DgiHangarPlugin, self).__init__(layoutID=nat.R.aliases.common.none(), model=model_class)

            @classmethod
            def getPathToResource(cls):
                return url

            @classmethod
            def getDependencies(cls):
                return []

            @classmethod
            def getViewAlias(cls):
                return alias

            @classmethod
            def isPluginEnabled(cls):
                return cls._enabled

            @classmethod
            def startListening(cls):
                cls._collected = True

            @classmethod
            def stopListening(cls):
                cls._collected = False

            def _onLoaded(self, *args, **kwargs):
                super(DgiHangarPlugin, self)._onLoaded(*args, **kwargs)
                backend = type(self)._backend
                if backend is not None:
                    backend._instance_loaded(self)
                return

            def _finalize(self):
                backend = type(self)._backend
                if backend is not None:
                    backend._instance_finalized(self)
                super(DgiHangarPlugin, self)._finalize()
                return

        return DgiHangarPlugin

    def _instance_loaded(self, presenter):
        key = id(presenter)
        if key in self._instances:
            return
        if self._instances:
            self._diag.warning('hangar.instance', diagnostics.CATEGORY_STATE, 'a second hangar instance appeared while %d are still live' % len(self._instances), component=self._component, context='hangar')
        runtime = instance.InstanceRuntime('hangar', self._component, presenter.getViewModel(), self._configure, self._diag,
                                           request_owner=self._owner if self._interactive else None)
        self._instances[key] = runtime
        self._diag.lifecycle('hangar.create', 'id=%s native presenter loaded; live=%d' % (runtime.instance_id, len(self._instances)), component=self._component, context='hangar')
        try:
            runtime.attach()
        except Exception:
            self._instances.pop(key, None)

        return

    def _instance_finalized(self, presenter):
        runtime = self._instances.pop(id(presenter), None)
        if runtime is not None:
            runtime.dispose()
            self.disposed_instances += 1
            self._diag.lifecycle('hangar.registry', 'id=%s removed from the registry; live=%d' % (
             runtime.instance_id, len(self._instances)), component=self._component, context='hangar')
        return

    def live_instances(self):
        return len(self._instances)

    def _sync_visibility(self, nat, visible):
        cls = self._cls
        get_service = getattr(nat, 'get_service', None)
        if cls is None or get_service is None or not cls._collected:
            return
        try:
            get_service().setPluginVisibility(self._alias, visible)
        except Exception as exc:
            self._diag.warning('hangar.visibility', diagnostics.CATEGORY_BACKEND, 'setPluginVisibility failed: %s' % exc, component=self._component, context='hangar')

        return

    def _unload(self, nat):
        if self._cls is not None:
            self._cls._enabled = False
            self._sync_visibility(nat, False)
            if self._cls._backend is self:
                self._cls._backend = None
        for runtime in list(self._instances.values()):
            runtime.dispose()

        self._instances.clear()
        return
