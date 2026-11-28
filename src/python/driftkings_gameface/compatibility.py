# -*- coding: utf-8 -*-
"""
Version-aware capability evaluation (fail closed).
The evaluator never inspects the game itself: the caller (a future native
adapter) supplies the realm, version string and the set of APIs it probed.
A capability is ENABLED only if ALL of the following hold:
* the realm is a supported target (EU, NA, ASIA, CT; RU/Lesta is out of scope),
* a rule exists whose realm and version prefix match the reported client,
* every API the rule requires was reported as available,
* the rule is client-validated, or the caller explicitly allowed
  unvalidated (source-verified only) rules.
Everything else is DISABLED with explicit reasons. There are no broad version
assumptions: unknown versions never match.
"""
from __future__ import absolute_import

import re

from . import diagnostics

SUPPORTED_REALMS = ('EU', 'NA', 'ASIA', 'CT', 'CN')
UNSUPPORTED_REALMS = ('RU',)
ENABLED = 'enabled'
DISABLED = 'disabled'
# Capability identifiers (aligned with registry.TRANSPORTS plus the bridge).
CAP_OWN_WINDOW = 'own_window'
CAP_HANGAR_PLUGIN = 'hangar_plugin'
CAP_RESULTS_PLUGIN = 'results_plugin'
CAP_JS_BRIDGE = 'js_bridge'
CAPABILITIES = (CAP_OWN_WINDOW, CAP_HANGAR_PLUGIN, CAP_RESULTS_PLUGIN, CAP_JS_BRIDGE)
# Reasons.
REASON_REALM_UNSUPPORTED = 'realm_unsupported'
REASON_REALM_UNKNOWN = 'realm_unknown'
REASON_VERSION_UNKNOWN = 'version_unknown'
REASON_NO_RULE = 'no_matching_rule'
REASON_API_MISSING = 'api_missing'
REASON_UNVALIDATED = 'not_client_validated'
REASON_UNKNOWN_CAPABILITY = 'unknown_capability'

_VERSION_RE = re.compile(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?')


def parse_version(text):
    """
    Extract a numeric version tuple from strings such as ``'v.2.4.2.0 Common Test #996'``.
    Returns a tuple of 3 or 4 ints, or ``None`` when nothing parsable is found.
    """
    try:
        match = _VERSION_RE.search(text)
    except TypeError:
        return None
    if match is None:
        return None
    return tuple(int(g) for g in match.groups() if g is not None)


class ClientInfo(object):
    """What the host environment reported about the client."""

    def __init__(self, realm, version_text, available_apis=()):
        self.realm = realm.upper() if hasattr(realm, 'upper') else realm
        self.version_text = version_text
        self.version = parse_version(version_text) if version_text is not None else None
        self.available_apis = frozenset(available_apis)

    def __repr__(self):
        return 'ClientInfo(realm=%r, version=%r)' % (self.realm, self.version)


class CapabilityRule(object):
    """
    Allow-list entry.
    ``version_prefixes`` are tuples such as ``(2, 4, 2)``; a client matches when
    its version starts with one of them. ``client_validated`` must stay False
    until the capability was observed working in a real client of that build.
    """

    def __init__(self, capability, realms, version_prefixes, requires_apis=(), client_validated=False, evidence=''):
        if capability not in CAPABILITIES:
            raise ValueError('unknown capability: %r' % (capability,))
        for realm in realms:
            if realm not in SUPPORTED_REALMS:
                raise ValueError('unsupported realm in rule: %r' % (realm,))
        self.capability = capability
        self.realms = tuple(realms)
        self.version_prefixes = tuple(tuple(p) for p in version_prefixes)
        self.requires_apis = frozenset(requires_apis)
        self.client_validated = client_validated
        self.evidence = evidence

    def matches(self, client):
        if client.realm not in self.realms or client.version is None:
            return False
        for prefix in self.version_prefixes:
            if client.version[:len(prefix)] == prefix:
                return True
        return False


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


# APIs the future native adapter must confirm before the matching capability
# can be enabled (names are DGI-internal probe keys, not client symbols).
API_WULF_VIEW = 'wulf.view'
API_WULF_WINDOW = 'wulf.window'
API_RESOURCE_TREE = 'resource.R'
API_USER_MISSION_PLUGINS = 'hangar.user_missions_plugin_model'
API_RESULTS_PLUGIN_PATHS = 'results.progression_plugin_path'

# Initial allow-list. Every entry is SOURCE-VERIFIED ONLY (client_validated=False):
# DGI itself has not yet run in any client. EU/CT prefixes come from the
# reference trees audited in Phase 0/1B; NA and ASIA have no reference, so no
# rule exists and they fail closed.
DEFAULT_RULES = (
    CapabilityRule(CAP_OWN_WINDOW, ('EU',), [(2, 4, 1)],[API_WULF_VIEW, API_WULF_WINDOW, API_RESOURCE_TREE],evidence='wulf Model/View/Window identical in EU 2.4.1 and CT 2.4.2 sources'),
    CapabilityRule(CAP_OWN_WINDOW, ('CT',), [(2, 4, 2)],[API_WULF_VIEW, API_WULF_WINDOW, API_RESOURCE_TREE], evidence='wulf Model/View/Window in CT 2.4.2 sources'),
    CapabilityRule(CAP_JS_BRIDGE, ('EU',), [(2, 4, 1)], [API_WULF_VIEW], evidence='ViewModel string property + Command in sources'),
    CapabilityRule(CAP_JS_BRIDGE, ('CT',), [(2, 4, 2)], [API_WULF_VIEW], evidence='ViewModel string property + Command in sources'),
    CapabilityRule(CAP_HANGAR_PLUGIN, ('EU',), [(2, 4, 1)], [API_USER_MISSION_PLUGINS, API_WULF_VIEW], evidence='UserMissionsPresenter/UserMissionsPluginModel identical in EU and CT sources; JS loader read in CT hangar bundle'),
    CapabilityRule(CAP_HANGAR_PLUGIN, ('CT',), [(2, 4, 2)], [API_USER_MISSION_PLUGINS, API_WULF_VIEW], evidence='UserMissionsPresenter + CT hangar bundle loadPlugin'),
    CapabilityRule(CAP_RESULTS_PLUGIN, ('CT',), [(2, 4, 2)], [API_RESULTS_PLUGIN_PATHS, API_WULF_VIEW], evidence='battle results progression models expose PATH to JS plugins (CT sources); results-side JS loader NOT inspected'),
)


class CompatibilityLayer(object):
    def __init__(self, rules=None, allow_unvalidated=False, collector=None):
        self._rules = tuple(DEFAULT_RULES if rules is None else rules)
        self.allow_unvalidated = allow_unvalidated
        self._diag = collector if collector is not None else diagnostics.default_collector()

    def evaluate(self, capability, client):
        """Return a :class:`CapabilityDecision` for ``capability`` on ``client``."""
        if capability not in CAPABILITIES:
            return self._decide(capability, [REASON_UNKNOWN_CAPABILITY])
        realm = client.realm
        if realm in UNSUPPORTED_REALMS:
            return self._decide(capability, [REASON_REALM_UNSUPPORTED])
        if realm not in SUPPORTED_REALMS:
            return self._decide(capability, [REASON_REALM_UNKNOWN])
        if client.version is None:
            return self._decide(capability, [REASON_VERSION_UNKNOWN])
        candidates = [r for r in self._rules if r.capability == capability and r.matches(client)]
        if not candidates:
            return self._decide(capability, [REASON_NO_RULE])
        last = None
        for rule in candidates:
            reasons = []
            missing = sorted(rule.requires_apis - client.available_apis)
            if missing:
                reasons.append(REASON_API_MISSING + ':' + ','.join(missing))
            if not rule.client_validated and not self.allow_unvalidated:
                reasons.append(REASON_UNVALIDATED)
            if not reasons:
                return CapabilityDecision(capability, ENABLED, (), rule.evidence)
            last = reasons
        return self._decide(capability, last)

    def evaluate_all(self, client):
        return dict((c, self.evaluate(c, client)) for c in CAPABILITIES)

    def _decide(self, capability, reasons):
        decision = CapabilityDecision(capability, DISABLED, reasons)
        self._diag.info('compat.evaluate', '%s disabled: %s' % (capability, ', '.join(reasons)), category=diagnostics.CATEGORY_COMPAT, compatibility=DISABLED)
        return decision
