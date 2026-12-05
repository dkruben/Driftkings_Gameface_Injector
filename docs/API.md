# DGI API (0.1.0)

Status: implemented and unit-tested with **simulated natives**. Nothing here has been validated again in a real client since the Stage 2 consolidation; the Hangar route is the one a reference consumer used before. The Battle window is **experimental**.

Python package `driftkings_gameface` (Python 2.7 and 3.x, standard library only; importing it makes no native call). JavaScript: ES5, `dgi_runtime.js` served at `coui://gui/gameface/mods/dgi/dgi_runtime.js` (defines `window.DGI`).

## Public and internal

| Public (kept compatible in 0.1.x) | Internal (may change without notice) |
|---|---|
| `Framework` and its methods, `__version__` | `Registry`, `ComponentSpec` internals, `LifecycleManager`, `ComponentLifecycle`, `InjectionManager` |
| `injector` status constants, `InjectionResult` (`status`, `name`, `reason`, `transport`, `ok`) | `Backend`/`BackendResult` (only needed to write a custom backend, still unstable) |
| `adapters.hangar_plugin.HangarPluginBackend` | `adapters.instance`, `adapters.hangar_requests`, `adapters.native_resources`, `adapters.natives.load_*` |
| `adapters.battle_window.BattleWindowBackend` (**experimental**) | `adapters.wulf_model.payload_model_class` and the model class it builds |
| `adapters.natives.detect_client_info`, `compatibility.ClientInfo`, `CompatibilityLayer.evaluate/evaluate_all`, capability constants | `build_info` (diagnostic label only; never branch on it) |
| `bridge.BridgeChannel` (as handed to `configure`), `bridge` outcome constants, `bridge.ViewSink`, `adapters.wulf_model.WulfModelSink.send/send_ack` | JS `loader`, `lifecycle`, `keymap`, and every non-listed JS member |
| `diagnostics.DiagnosticsCollector.records()` | Python module layout not listed here |
| JS `DGI.runtime`, `DGI.domHost`, `DGI.engineModel.createModelSource` | |

## Framework

```python
fw = Framework(client, backends=None, collector=None)
```
`client`: a `ClientInfo` (normally `natives.detect_client_info()`). `backends`: `{'hangar_plugin': ..., 'own_window': ...}`; a transport without a backend reports `UNSUPPORTED`. `collector`: optional `DiagnosticsCollector`.

| Method | Behavior |
|---|---|
| `register_view(name, owner, context, resource, transport='own_window', scripts=(), styles=(), modules=(), requires=None)` | Registers a component. Returns `True` if new, `False` if identical (idempotent). Raises `InvalidSpecError` (bad field), `OwnershipError` (name or resource key owned by someone else), `DuplicateRegistrationError` (same name and owner, different spec). Nothing native happens and nothing proves the resource exists. |
| `activate(name, context)` | Returns an `InjectionResult`; **does not raise** for unsupported or failed activation. |
| `get_status(name)` | Lifecycle state (`REGISTERED`, `INITIALIZING`, `ACTIVE`, `DISPOSING`, `DISPOSED`, `FAILED`) or `None` if never activated. |
| `remove_view(name, owner)` | Owner only (`OwnershipError` otherwise; unknown name raises `NotRegisteredError`). Deactivates, closes the bridge, unregisters. If cleanup `FAILED` the component stays registered and can be removed again. |
| `shutdown()` | Disposes every component and returns `{name: disposed?}`. |
| `bridge_for(name)` | A framework-level `BridgeChannel` for **custom** backends only. The built-in backends give the consumer a channel per native view through `configure`. |

Field rules: `name` `[A-Za-z][A-Za-z0-9_]{0,63}`; `owner` dotted lowercase id (`my.mod.id`); `context` one of `lobby, hangar, battle, window`; `transport` one of `own_window, hangar_plugin`; `resource` `mods/<mod>/<segment>[/<segment>...]` (lowercase) resolving to `R.mods.<mod>.<segment>`; asset URLs `coui://...`, unique. `scripts`/`styles`/`requires` are **recorded for ownership and ordering checks; Python does not load them**: your Gameface page loads them (see `DGI.runtime`).

### Activation statuses

`ACTIVE`, `ALREADY_ACTIVE` (success, `result.ok` is true) · `UNSUPPORTED` (a native API or backend is missing) · `REFUSED` (capability disabled by native detection) · `INVALID` (unknown component, context mismatch, bad asset order) · `FAILED` (backend failed; completed steps were rolled back) · `INACTIVE` (returned by deactivation). `result.reason` is human-readable text for logs; do not parse it.

## Native capabilities

`compatibility.CAPABILITIES = ('own_window', 'hangar_plugin', 'js_bridge')`. A capability is **enabled when every native API it needs was found**; realm and game version are diagnostic only and never gate anything.

| Capability | Needs |
|---|---|
| `hangar_plugin` | `hangar.user_missions_plugin_model`, `wulf.view`, `resource.R` |
| `own_window` | `wulf.view`, `wulf.window`, `resource.R` |
| `js_bridge` | `wulf.view` |

```python
from driftkings_gameface.compatibility import CompatibilityLayer
decision = CompatibilityLayer().evaluate('hangar_plugin', client)    # decision.enabled, decision.reasons ('api_missing:<api>')
```
Symbol presence is necessary, not sufficient: each backend still checks its natives when it loads and reports `UNSUPPORTED` or `FAILED`.

## Backends

**`HangarPluginBackend(component, plugin_url, configure, natives=None, collector=None, interactive=False)`** registers a native user-missions plugin whose JavaScript module is `plugin_url` (an ES module with `default.plugin()`; see the Hangar example). `interactive=True` also enables JavaScript requests. The client has no unregister call: disposal disables the plugin; the class remains for the process lifetime. The plugin exists only while the native user-missions widget is mounted. `live_instances()` reports the current number of views.

**`BattleWindowBackend(component, configure=None, natives=None, collector=None)`** (experimental) opens one owned Gameface window per battle once the battle application is initialized (one deferred tick, no timers or polling) and destroys it at battle end, view finalization or unload. Activation only installs session hooks. It reads no player, vehicle or arena data. Not validated in a live battle. Without `configure` the window content is static.

Both: `configure(channel, sink)` is called **once per native view instance**; it registers commands and publishes data, and may return a disposer called at disposal. Exceptions in `configure` roll that instance back and are reported, not raised to the game. Instance ids look like `hangar#3` / `battle#2` (`channel.instance_id`).

## Bridge protocol

The view model has three string properties, `component` (your component name; the JS side finds its model by this value), `payload` (**latest** envelope only), `ack`; and the command `onReady` (plus `onRequest` for interactive Hangar views).

**Python to JavaScript:** `channel.publish(type, data)` writes `{"v":1,"seq":n,"type":type,"data":data}` into `payload` (JSON, sorted keys, no NaN, at most 64 KiB; `type` matches `[A-Za-z][A-Za-z0-9_.]{0,63}`). Returns `published | duplicate | buffered | rejected | closed`. Because `payload` holds only the latest envelope, a page must keep what it needs. `sink.send_ack(text)` writes the `ack` property (conventionally `{"v":1,"ack":"onReady",...,"instance_id":...}`).

**JavaScript to Python:** `model.onReady()` (no argument) and, for interactive Hangar views, `model.onRequest({request: JSON.stringify(...)})`. Register handlers with `channel.register_command(name, handler, arg_type=None|'string'|'bool'|'number'|'object'|'array', validator=None, required=False)`. `channel.handle_command` never raises; reasons: `unknown_command`, `unexpected_argument`, `missing_argument`, `bad_argument_type`, `argument_rejected`, `handler_error`, `closed`.

**Requests (interactive Hangar).** Register one command per operation as `request_<operation>` with `arg_type='object', required=True`. JS sends

```json
{"request_id": "r1", "instance_id": "hangar#3", "operation": "ping", "args": {}}
```
(exactly these four keys; `request_id` `[A-Za-z0-9_-]{1,64}`, fresh for each request; keep one in flight). Python replies through the same envelope with type `hangar.response`:

```json
{"request_id": "r1", "instance_id": "hangar#3", "owner": "<registered owner>", "ok": true, "value": <handler result>}
{"request_id": "r1", "instance_id": "hangar#3", "owner": "...", "ok": false, "error": "<code>"}
```
Accept a response only when `instance_id` is your live instance and `request_id` is the pending one. Error codes: `invalid_request_map`, `request_too_large`, `invalid_json`, `invalid_request` (shape), `invalid_request_id`, `stale_instance`, `invalid_response` (result not serializable or over 64 KiB), plus the command reasons above. Requests answered with a null `request_id` could not be attributed.

## JavaScript

- `DGI.domHost.createDomHost(document, {console})` is the host the runtime uses to add and remove `<link>`/`<script>` nodes.
- `DGI.runtime.createRuntime(host)`: `start(name, {styles, scripts}, onDone)` (`started|duplicate|rejected|disposed`; `onDone({status: 'ready'|'failed'|'cancelled'})`), `claim(name, owner)` (an object with `dispose()`; refused and disposed at once if the component was stopped meanwhile), `stop(name)`, `dispose()`, `state(name)`, `errors()`, `owners.guard(name, fn)` (a wrapper that does nothing after `stop`).
- `DGI.engineModel.createModelSource(window, {mode: 'subview'|'root', marker})` returns `find, read, watch, command, dispose`. `'subview'`: Hangar (the model is a child view of the document); `'root'`: owned window (the document's own model). `read()` gives `{present, resId, payload, ack}`; `command(name, arg)` returns `true` if the model function ran.
- Component names are stored in a `$`-prefixed map: names such as `constructor` or `__proto__` are ordinary names.

## Ownership

One `owner` per mod (`my.mod.id`). A component name and a resource key belong to the first owner that registers them; only that owner can remove them. Use a unique resource namespace (`mods/<your_mod>/...`) and a unique `gameface/mods/<your_mod>/` folder. `mods/dgi/` is reserved for the framework.

## Lifecycle and disposal

`REGISTERED -> INITIALIZING -> ACTIVE -> DISPOSING -> DISPOSED`; `FAILED` can be cleaned up and retried. Disposal runs the registered disposers in reverse order, retries only failed ones and records failures instead of raising. `DISPOSED` means DGI ran its cleanup; it does not prove the client released native views or DOM nodes. After disposal late callbacks and requests are ignored. Use `remove_view` for one component and `shutdown` at `fini`.

## Errors

Registration raises (`InvalidSpecError`, `OwnershipError`, `DuplicateRegistrationError`, `NotRegisteredError`); activation, deactivation and the bridge return statuses. Diagnostics (`framework.diagnostics.records()`) carry component, context, operation, category (`invalid, conflict, state, compat, unsupported, backend, cleanup, bridge`) and message; WARNING and above go to the logger `DGI`.

## Version

`driftkings_gameface.__version__` is `'0.1.0'`. `build_info.BUILD_VERSION` is a diagnostic label and must not be used for feature decisions.
