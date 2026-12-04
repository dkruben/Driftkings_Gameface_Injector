# DGI API Design (Phase 1A, as implemented)

Package: `src/python/driftkings_gameface` (Python 2.7 and 3.x compatible, standard library only). JS: `src/gameface/core/*.js` (ES5, UMD: `module.exports` under Node, `window.DGI.*` otherwise).

Status of everything below: **Implemented and unit-tested; not client-validated; no native backend.** Importing the package performs no native call.

## 1. Python

### 1.1 `Framework` (facade, `__init__.py`)
```python
fw = Framework(client, allow_unvalidated=False, backends=None, collector=None)
fw.register_view(name, owner, context, resource, transport='own_window',
                 scripts=(), styles=(), modules=(), requires=None) -> bool   # True new / False identical
fw.activate(name, context) -> InjectionResult
fw.bridge_for(name) -> BridgeChannel
fw.get_status(name) -> lifecycle state | None
fw.remove_view(name, owner) -> InjectionResult        # owner only; keeps registration if cleanup failed
fw.shutdown() -> {name: disposed?}
```
Difference from the README proposal: `register_view` takes an explicit `owner`; assets are part of the registration (no separate `inject_assets`), because the registry must see the whole spec to detect conflicts.

### 1.2 `registry`
- `ComponentSpec(name, owner, context, resource, transport, scripts, styles, modules, requires, schema_version)` — immutable, hashable, value-equal.
  - `name`: `[A-Za-z][A-Za-z0-9_]{0,63}` · `owner`: dotted lowercase id · `resource`: `mods/<mod>/<seg>[/<seg>…]` (lowercase, 2–15 segments, no `..`) · asset URLs: `coui://…`, unique, no `..`.
  - `context ∈ {lobby, hangar, battle, results, window}`; `transport ∈ {own_window, hangar_plugin, results_plugin}`.
  - `requires`: `{asset: [prerequisite assets]}` (ordering contract, checked by the injector).
- `Registry(collector=None)`: `build`, `register`, `unregister(name, owner)`, `get` (raises), `find` (None), `names`, `by_owner`, `owner_of_resource`, `failures`.
- Rules: identical spec+owner → idempotent (`False`); same name other owner → `OwnershipError`; same name same owner different spec → `DuplicateRegistrationError`; resource key already claimed by another component → `OwnershipError`; only the owner may unregister.
- A registry entry says nothing about the resource existing in the client.

### 1.3 `lifecycle`
States `REGISTERED, INITIALIZING, ACTIVE, DISPOSING, DISPOSED, FAILED`.
```
REGISTERED   -> INITIALIZING | DISPOSING
INITIALIZING -> ACTIVE | FAILED | DISPOSING
ACTIVE       -> DISPOSING
DISPOSING    -> DISPOSED | FAILED
FAILED       -> DISPOSING            (cleanup / retry)
DISPOSED     -> (terminal)
```
`ComponentLifecycle.initialize(steps)` runs steps (each returns a disposer or `None`); on failure rolls back completed steps LIFO and ends `FAILED`. `dispose()` is idempotent and retries only failed disposers; failures stay in `cleanup_errors`. `guard(cb)` returns a wrapper that does nothing once disposal began. `LifecycleManager.acquire/get/state_of/dispose/dispose_all`.

### 1.4 `bridge`
Envelope `{"v":1,"seq":n,"type":t,"data":…}`; JSON with `allow_nan=False`, sorted keys, ≤64 KiB. States `detached → attached → ready → closed`.
- `publish(type, data)` → `published | duplicate | buffered | rejected | closed`. Buffers while detached/not ready/sink unavailable/sink raising (latest per type wins, ≤32 types); flushes on `attach`/`mark_js_ready`.
- `register_command(name, handler, arg_type=None|'string'|'bool'|'number'|'object'|'array', validator=None, required=False)`; `handle_command(name, arg)` returns `CommandResult(ok, reason)` and never raises (reasons: `unknown_command`, `unexpected_argument`, `missing_argument`, `bad_argument_type`, `argument_rejected`, `handler_error`, `closed`).
- `ViewSink` (`is_available()`, `send(text)`) is the only boundary to the engine; **no native sink exists yet**.

**Experimental Hangar requests.** Opt in with `HangarPluginBackend(..., interactive=True)`. In the existing per-view `configure(channel, sink)`, register each allowed operation as `channel.register_command('request_' + operation, handler, arg_type='object', required=True, validator=...)`. Supply `channel.instance_id` to the JS view in its initial data or readiness acknowledgment. The owner is taken from the registered Python spec.

Send `onRequest` with one WULF map `{request: JSON.stringify(payload)}`. The nested JSON text contains exactly `request_id`, `instance_id`, `operation` and an `args` object. Use a fresh request ID for each request and keep one in flight per view. The response uses the existing envelope, with type `hangar.response` and data containing `request_id`, `instance_id`, `owner`, `ok` and either `value` or `error`. Accept replies only for the live instance and pending ID. Unparseable, oversized or unidentifiable JSON can return an error with a null request ID. The sole textual request field and complete serialized response envelopes are limited to 64 KiB. Commands and the WULF binding are removed at disposal.

### 1.5 `compatibility`
`ClientInfo(realm, version_text, available_apis)`; `CompatibilityLayer(rules=None, allow_unvalidated=False).evaluate(capability, client) -> CapabilityDecision(status, reasons)`.
**Capability-based (0.1.0-poc.16).** A capability is enabled when every native API it requires was reported in `available_apis`. The requirements are the table `CAPABILITY_REQUIREMENTS`. Realm, game version, patch and build are diagnostic metadata only; no allow-list of realms, versions or builds exists and none gates activation. `allow_unvalidated`, `rules` and `client_validated` are deprecated: accepted, ignored, and noted once as a diagnostic. Missing APIs disable only the dependent capability, with one `api_missing:<api>` reason per API. Symbol presence is not sufficient on its own: each backend performs its own controlled initialisation and reports failure via `BackendResult`.

### 1.6 `injector`
`InjectionManager(registry, lifecycles, compat, client, backends=None)`. `activate(name, context)` order: component known → context equals registered → asset order valid (`check_asset_order`) → not already INITIALIZING/ACTIVE → capability enabled → backend supported → lifecycle `initialize([backend.load])`.
Statuses: `ACTIVE`, `ALREADY_ACTIVE`, `UNSUPPORTED`, `REFUSED`, `INVALID`, `FAILED`, `INACTIVE` (deactivate). Defaults: every transport uses `UnsupportedBackend` → `UNSUPPORTED`. No fallback exists to any other backend or to OpenWG.
Backend interface: `is_supported()`, `load(spec) -> BackendResult(status in OK|UNSUPPORTED|FAILED, detail, disposer)`.

### 1.7 `diagnostics`
`DiagnosticsCollector(capacity=500)`; records carry component, context, state, operation, category, compatibility, cleanup, message. Categories: `none, invalid, conflict, state, compat, unsupported, backend, cleanup, bridge`. Only WARNING+ goes to logger `DGI`; INFO stays in memory.

## 2. JavaScript
All environment access goes through an explicit `host`: `loadStyle(url, ok, err) → handle`, `loadScript(url, ok, err) → handle` (`handle.remove()` required, `handle.cancel()` optional); optional `addListener/removeListener/log`.
- `loader.createLoader(host)`: `load(name, {styles, scripts}, onDone)` → `started|duplicate|rejected` (styles first, then scripts, one at a time; URLs owned by one component; failure removes nodes and releases URLs); `cancel`, `dispose`, `disposeAll`, `status`, `ownerOf`.
- `lifecycle.createOwnerRegistry(host)`: `claim`, `retire`, `release`, `addDisposer`, `listen`, `guard`, `dispose`, `disposeAll`, `state`, `errors`.
- `runtime.createRuntime(host)`: `start`, `claim` (refuses and disposes owners claimed after stop — late script execution), `stop`, `dispose`, `state`, `errors`.
- Missing host capabilities throw `DgiError('missing_capability')`.
- JS: `DGI.domHost.createDomHost(document, {console})` (host contract of the loader) and `DGI.engineModel.createModelSource(env, {mode: 'subview'|'root', marker})` → `find/read/watch/command/dispose`.

## 2.1 Upstream reference
OpenWG Gameface (MIT) is a technical reference for injection contracts, not a dependency: https://gitlab.com/openwg/wot.gameface, tag `v1.2.2`, commit `ca0d87251e68aec578d2bf3356c004236a5e406b`. DGI implements its own code and keeps working beside it.

## 3. Stability
Experimental. Names and shapes may change before the first client PoC.
