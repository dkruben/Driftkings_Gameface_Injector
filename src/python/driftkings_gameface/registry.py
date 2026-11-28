# -*- coding: utf-8 -*-
"""
Component specifications and the ownership-aware registry.
Pure Python: no native World of Tanks API is imported or invoked. A successful
registration only records an intent in memory; it does NOT prove that the
resource exists in the client or that anything was injected into Gameface.
"""
from __future__ import absolute_import

import re

from . import diagnostics

try:  # Python 2
    string_types = (basestring,)  # noqa: F821
except NameError:  # pragma: no cover - Python 3
    string_types = (str,)

CONTEXTS = ('lobby', 'hangar', 'battle', 'results', 'window')
TRANSPORTS = ('own_window', 'hangar_plugin', 'results_plugin')
SCHEMA_VERSION = 1

_NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
_OWNER_RE = re.compile(r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$')
_SEGMENT = r'[a-z0-9][a-z0-9_]*'
# Slash separated key inside the mod's own subtree: mods/<mod_id>/<segment>[/<segment>...]
_RESOURCE_RE = re.compile(r'^mods/%s(/%s){1,14}$' % (_SEGMENT, _SEGMENT))
_ASSET_URL_RE = re.compile(r'^coui://[A-Za-z0-9_\-./]+$')
MAX_OWNER_LENGTH = 128


class RegistryError(Exception):
    """Base class of registry failures."""


class InvalidSpecError(RegistryError, ValueError):
    pass


class DuplicateRegistrationError(RegistryError):
    """Same component name registered again with a different spec/owner."""


class OwnershipError(RegistryError):
    """Resource key or component owned by someone else."""


class NotRegisteredError(RegistryError, KeyError):
    pass


def _check_name(value):
    if not isinstance(value, string_types) or not _NAME_RE.match(value):
        raise InvalidSpecError('invalid component name: %r' % (value,))
    return str(value)


def _check_owner(value):
    if (not isinstance(value, string_types) or len(value) > MAX_OWNER_LENGTH
            or not _OWNER_RE.match(value)):
        raise InvalidSpecError('invalid owner id: %r' % (value,))
    return str(value)


def _check_resource(value):
    if not isinstance(value, string_types) or not _RESOURCE_RE.match(value):
        raise InvalidSpecError('invalid resource key: %r' % (value,))
    return str(value)


def validate_resource_key(value):
    """Public validator for slash-separated resource keys (``mods/<mod>/<seg>[/<seg>...]``)."""
    return _check_resource(value)


def _check_assets(label, value):
    if value is None:
        value = ()
    if isinstance(value, string_types) or not hasattr(value, '__iter__'):
        raise InvalidSpecError('%s must be a sequence of URLs' % label)
    items = []
    for url in value:
        if (not isinstance(url, string_types) or '..' in url
                or not _ASSET_URL_RE.match(url)):
            raise InvalidSpecError('invalid %s asset URL: %r' % (label, url))
        if url in items:
            raise InvalidSpecError('duplicate %s asset: %s' % (label, url))
        items.append(str(url))
    return tuple(items)


def _check_requires(value):
    """``requires`` maps an asset URL to the asset URLs that must load before it."""
    if value is None:
        return ()
    if not isinstance(value, dict):
        raise InvalidSpecError('requires must be a dict')
    pairs = []
    for asset in sorted(value):
        deps = value[asset]
        if (not isinstance(asset, string_types) or isinstance(deps, string_types)
                or not hasattr(deps, '__iter__')):
            raise InvalidSpecError('malformed requires entry for %r' % (asset,))
        pairs.append((str(asset), tuple(str(d) for d in deps)))
    return tuple(pairs)


class ComponentSpec(object):
    """Immutable description of one UI component."""

    __slots__ = ('name', 'owner', 'context', 'resource', 'transport', 'scripts', 'styles', 'modules', 'requires', 'schema_version')

    def __init__(self, name, owner, context, resource, transport='own_window', scripts=(), styles=(), modules=(), requires=None, schema_version=SCHEMA_VERSION):
        if context not in CONTEXTS:
            raise InvalidSpecError('unknown context: %r' % (context,))
        if transport not in TRANSPORTS:
            raise InvalidSpecError('unknown transport: %r' % (transport,))
        if schema_version != SCHEMA_VERSION:
            raise InvalidSpecError('unsupported schema_version: %r' % (schema_version,))
        values = (
            ('name', _check_name(name)),
            ('owner', _check_owner(owner)),
            ('context', context),
            ('resource', _check_resource(resource)),
            ('transport', transport),
            ('scripts', _check_assets('scripts', scripts)),
            ('styles', _check_assets('styles', styles)),
            ('modules', _check_assets('modules', modules)),
            ('requires', _check_requires(requires)),
            ('schema_version', schema_version),
        )
        for key, value in values:
            object.__setattr__(self, key, value)

    def __setattr__(self, key, value):
        raise AttributeError('ComponentSpec is immutable')

    def _key(self):
        return tuple(getattr(self, n) for n in self.__slots__)

    def __eq__(self, other):
        return isinstance(other, ComponentSpec) and self._key() == other._key()

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return 'ComponentSpec(%s owner=%s resource=%s transport=%s)' % (
            self.name, self.owner, self.resource, self.transport)

    def all_assets(self):
        return self.styles + self.scripts + self.modules


class Registry(object):
    """In-memory component registry with ownership checks."""

    def __init__(self, collector=None):
        self._diag = collector if collector is not None else diagnostics.default_collector()
        self._by_name = {}
        self._by_resource = {}
        self._failures = []

    # -- registration ----------------------------------------------------
    def build(self, name, owner, context, resource, **kwargs):
        """Create a :class:`ComponentSpec`, recording invalid input as a failure."""
        try:
            return ComponentSpec(name, owner, context, resource, **kwargs)
        except InvalidSpecError as exc:
            self._fail('build', exc, name if isinstance(name, string_types) else None, None)
            raise

    def register(self, spec):
        """
        Register ``spec``.
        Returns ``True`` if newly registered and ``False`` if an identical
        spec (same owner included) was already registered (idempotent no-op).
        Raises a :class:`RegistryError` subclass otherwise.
        """
        try:
            if not isinstance(spec, ComponentSpec):
                raise InvalidSpecError('register() expects a ComponentSpec')
            existing = self._by_name.get(spec.name)
            if existing is not None:
                if existing == spec:
                    return False
                if existing.owner != spec.owner:
                    raise OwnershipError('component %s is owned by %s, not %s' % (spec.name, existing.owner, spec.owner))
                raise DuplicateRegistrationError('component %s already registered with a different specification' % spec.name)
            holder = self._by_resource.get(spec.resource)
            if holder is not None:
                raise OwnershipError('resource %s is already claimed by component %s' % (spec.resource, holder))
        except RegistryError as exc:
            self._fail('register', exc, getattr(spec, 'name', None),
                       getattr(spec, 'context', None))
            raise
        self._by_name[spec.name] = spec
        self._by_resource[spec.resource] = spec.name
        return True

    def unregister(self, name, owner):
        """Remove ``name``; only its owner may do so. Returns the removed spec."""
        spec = self._by_name.get(name)
        try:
            if spec is None:
                raise NotRegisteredError(name)
            if spec.owner != owner:
                raise OwnershipError('component %s is owned by %s, not %s' % (name, spec.owner, owner))
        except RegistryError as exc:
            self._fail('unregister', exc, name, None)
            raise
        del self._by_name[name]
        del self._by_resource[spec.resource]
        return spec

    # -- lookup ----------------------------------------------------------
    def get(self, name):
        spec = self._by_name.get(name)
        if spec is None:
            raise NotRegisteredError(name)
        return spec

    def find(self, name):
        return self._by_name.get(name)

    def names(self):
        return sorted(self._by_name)

    def by_owner(self, owner):
        return sorted(n for n, s in self._by_name.items() if s.owner == owner)

    def owner_of_resource(self, resource):
        name = self._by_resource.get(resource)
        return None if name is None else self._by_name[name].owner

    def __contains__(self, name):
        return name in self._by_name

    def __len__(self):
        return len(self._by_name)

    # -- failure reporting ----------------------------------------------
    def failures(self):
        """Registration failures as ``(operation, component, error type, message)``."""
        return list(self._failures)

    def _fail(self, operation, exc, name, context):
        if isinstance(exc, InvalidSpecError):
            category = diagnostics.CATEGORY_INVALID
        else:
            category = diagnostics.CATEGORY_CONFLICT
        self._failures.append((operation, name, type(exc).__name__, str(exc)))
        self._diag.warning('registry.' + operation, category, str(exc), component=name, context=context)
