# -*- coding: utf-8 -*-
"""
Capability-based activation (fail closed).

Runtime activation depends only on native capabilities. A capability is ENABLED when every
native API it requires was reported as available by the caller's probe. The realm, the game
version, the patch and the build are DIAGNOSTIC metadata: they never enable or disable a
capability, and this module contains no allow-list of realms, versions or builds.

Deprecated arguments (``allow_unvalidated``, ``rules``) are accepted for backward compatibility,
ignored, and reported once as a diagnostic. They never recreate an identity-based gate.

The evaluator never inspects the game itself: the caller (the native adapter) supplies the set of
APIs it probed. Each required API is a DGI-internal probe key, not a client symbol. Symbol presence
is necessary but not sufficient: each backend still performs its own controlled initialisation and
reports failure through ``BackendResult`` (see ``injector``).
"""
from __future__ import absolute_import

import re

from . import diagnostics

ENABLED = 'enabled'
DISABLED = 'disabled'

# Capability identifiers (aligned with registry.TRANSPORTS plus the bridge).
CAP_OWN_WINDOW = 'own_window'
CAP_HANGAR_PLUGIN = 'hangar_plugin'
CAP_RESULTS_PLUGIN = 'results_plugin'
CAP_JS_BRIDGE = 'js_bridge'
CAPABILITIES = (CAP_OWN_WINDOW, CAP_HANGAR_PLUGIN, CAP_RESULTS_PLUGIN, CAP_JS_BRIDGE)

# Reasons.
REASON_UNKNOWN_CAPABILITY = 'unknown_capability'
REASON_API_MISSING = 'api_missing'

# DGI-internal probe keys (names are not client symbols).
API_WULF_VIEW = 'wulf.view'
API_WULF_WINDOW = 'wulf.window'
API_RESOURCE_TREE = 'resource.R'
API_USER_MISSION_PLUGINS = 'hangar.user_missions_plugin_model'
API_RESULTS_PLUGIN_PATHS = 'results.progression_plugin_path'

# The ONLY activation requirement: native APIs per capability.
CAPABILITY_REQUIREMENTS = {
    CAP_OWN_WINDOW: (API_WULF_VIEW, API_WULF_WINDOW, API_RESOURCE_TREE),
    CAP_JS_BRIDGE: (API_WULF_VIEW,),
    CAP_HANGAR_PLUGIN: (API_USER_MISSION_PLUGINS, API_WULF_VIEW, API_RESOURCE_TREE),
    CAP_RESULTS_PLUGIN: (API_RESULTS_PLUGIN_PATHS, API_WULF_VIEW),
}

# Deprecated module-level names, kept importable so existing imports do not break.
# They are not consulted by any activation path.
DEFAULT_RULES = ()
SUPPORTED_REALMS = ()
UNSUPPORTED_REALMS = ()

_VERSION_RE = re.compile(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?')


def parse_version(text):
    """
    Extract a numeric version tuple from strings such as ``'v.2.4.2.0 Common Test #996'``.
    Returns a tuple of 3 or 4 ints, or ``None`` when nothing parsable is found. Diagnostic only.
    """
    try:
        match = _VERSION_RE.search(text)
    except TypeError:
        return None
    if match is None:
        return None
    return tuple(int(g) for g in match.groups() if g is not None)


class ClientInfo(object):
    """What the host environment reported about the client. Realm and version are diagnostic."""

    def __init__(self, realm, version_text, available_apis=()):
        self.realm = realm.upper() if hasattr(realm, 'upper') else realm
        self.version_text = version_text
        self.version = parse_version(version_text) if version_text is not None else None
        self.available_apis = frozenset(available_apis)

    def __repr__(self):
        return 'ClientInfo(realm=%r, version=%r)' % (self.realm, self.version)


class CapabilityRule(object):
    """Deprecated. Accepted for backward compatibility; never consulted for activation."""

    def __init__(self, capability, realms=(), version_prefixes=(), requires_apis=(), client_validated=False, evidence=''):
        self.capability = capability
        self.realms = tuple(realms)
        self.version_prefixes = tuple(tuple(p) for p in version_prefixes)
        self.requires_apis = frozenset(requires_apis)
        self.client_validated = client_validated
        self.evidence = evidence


class CapabilityDecision(object):
    def __init__(self, capability, status, reasons=(), evidence=''):
        self.capability = capability
        self.status = status
        self.reasons = tuple(reasons)
        self.evidence = evidence

    @property
    def enabled(self):
        return self.status == ENABLED

    def __repr__(self):
        return 'CapabilityDecision(%s=%s %s)' % (self.capability, self.status, list(self.reasons))


class CompatibilityLayer(object):
    def __init__(self, rules=None, allow_unvalidated=False, collector=None):
        self._diag = collector if collector is not None else diagnostics.default_collector()
        ignored = []
        if rules is not None:
            ignored.append('rules')
        if allow_unvalidated:
            ignored.append('allow_unvalidated')
        if ignored:
            self._diag.info('compat.deprecated', 'ignored deprecated argument(s) %s: activation is capability-based'
                            % ', '.join(ignored), category=diagnostics.CATEGORY_COMPAT)

    def evaluate(self, capability, client):
        """Return a :class:`CapabilityDecision`. Only the required native APIs decide."""
        if capability not in CAPABILITY_REQUIREMENTS:
            return self._decide(capability, [REASON_UNKNOWN_CAPABILITY])
        required = CAPABILITY_REQUIREMENTS[capability]
        missing = [api for api in required if api not in client.available_apis]
        if missing:
            return self._decide(capability, [REASON_API_MISSING + ':' + api for api in missing])
        return CapabilityDecision(capability, ENABLED, (), 'native APIs reported: %s' % ', '.join(required))

    def evaluate_all(self, client):
        return dict((c, self.evaluate(c, client)) for c in CAPABILITIES)

    def _decide(self, capability, reasons):
        decision = CapabilityDecision(capability, DISABLED, reasons)
        self._diag.info('compat.evaluate', '%s disabled: %s' % (capability, ', '.join(reasons)),
                        category=diagnostics.CATEGORY_COMPAT, compatibility=DISABLED)
        return decision
