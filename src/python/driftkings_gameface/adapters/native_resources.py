# Reconstructed DGI source from 0.1.0-poc.14-g4b-topography with uncompyle6 3.9.2.
# Original Python 2.7 bytecode SHA-256: f6c97e02177fc3518668fb10ef71c2b2c95556584771789d3241830d9ec8b7b7
"""Resolution of ``R.mods.*`` resource ids declared through ``gui/gen_resources``.

A DGI resource key such as ``mods/dgi/hello_world/battle`` maps to the client
accessor ``R.mods.dgi.hello_world.battle()`` (the numeric ``resId`` is not
stable between runs and must never be persisted). The tree is built natively
from the JSON declarations; this module never registers anything.
"""
from __future__ import absolute_import
import numbers
from .. import registry
INVALID_RES_ID = -1

class ResourceError(Exception):
    pass


class InvalidResourceKey(ResourceError):
    pass


class ResourceUnavailable(ResourceError):
    """Key is well formed but the client has no such declaration (or it is invalid)."""
    pass


def resolve_resource(key, R=None):
    """Return the numeric resource id for ``key`` or raise :class:`ResourceError`."""
    try:
        key = registry.validate_resource_key(key)
    except registry.InvalidSpecError as exc:
        raise InvalidResourceKey(str(exc))

    if R is None:
        from gui.impl.gen import R
    node = R
    for part in key.split('/'):
        try:
            node = getattr(node, part)
        except AttributeError:
            raise ResourceUnavailable('R.%s is not declared (missing at %r)' % (key.replace('/', '.'), part))

    try:
        value = node()
    except Exception as exc:
        raise ResourceUnavailable('R.%s() failed: %s' % (key.replace('/', '.'), exc))

    if isinstance(value, bool) or not isinstance(value, numbers.Integral) or value == INVALID_RES_ID or value < 0:
        raise ResourceUnavailable('R.%s resolved to an invalid id: %r' % (key.replace('/', '.'), value))
    return int(value)
