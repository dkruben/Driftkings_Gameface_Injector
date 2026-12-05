# Integrating a mod with DGI

Status: written from the implemented API and the two examples; Hangar route is validated; Battle window is experimental (pending further live consumer validation). Reference: [API](API.md).

## Who is responsible for what

| DGI | Your mod |
|---|---|
| Detects the native capabilities it needs and reports `UNSUPPORTED`/`REFUSED` | Deciding which game clients your mod supports, and testing them |
| Registers the native Hangar plugin or Battle window and resolves your resource id | Your Gameface page, your Python logic and your data |
| One owner per component and resource; ordered, idempotent disposal | Using a unique owner, namespace and folder; calling `remove_view`/`shutdown` |
| Message bridge: payload, `onReady`, request/response, size and shape validation | What the messages mean; treating every JS argument as untrusted input |
| Not touching gameplay, input or the server | Doing the same in your own code |

RU / Lesta / Mir Tankov is outside the project's scope.

## Layout of a consumer mod

A consumer is its **own `.wotmod`** (it does not contain DGI and DGI does not contain it):

```text
meta.xml                                         <id>your.package.id</id> <version>
res/scripts/client/gui/mods/mod_<name>.pyc       Python 2.7 bytecode with init()/fini()
res/gui/gen_resources/<prefix>.<name>.json       Layout declarations for the native resource tree
res/gui/gameface/mods/<your_mod>/...             your HTML/JS/CSS
```
Compile Python with 2.7. The wotmod is a ZIP with **stored** (uncompressed) entries. [`build_tools/build_examples.py`](../build_tools/build_examples.py) shows a minimal, reproducible packer; it is a reference for the examples, not a release system.

## Resource namespace and ownership

- Pick `<your_mod>` once (`[a-z][a-z0-9_]*`) and use it everywhere: `R.mods.<your_mod>.<name>` in the declaration file, `mods/<your_mod>/<name>` in `register_view`, `coui://gui/gameface/mods/<your_mod>/` for assets. `mods/dgi/` belongs to the framework.
- `owner` is one dotted lowercase id per mod. Names and resource keys belong to the first owner that registers them.
- The declaration file for a Hangar plugin:
  `{"type":"Layout","id":"R.mods.<your_mod>.hangar","path":"/mods/<your_mod>/hangar","parameters":{"entrance":"hangar","impl":"virtual"}}`
  and for a Battle window:
  `{"type":"Layout","id":"R.mods.<your_mod>.battle","path":"coui://gui/gameface/mods/<your_mod>/battle.html","parameters":{"entrance":"battle","impl":"gameface"}}`.
  These were taken from the earlier proof of concept; the client must accept them in your setup (pending native validation of the examples).

## Safe initialization

```python
def init():
    try:
        from driftkings_gameface.adapters import natives     # ImportError: DGI is not installed -> log and stop
    except ImportError: ...
    client = natives.detect_client_info()
    fw = Framework(client, backends={...})
    fw.register_view(...)                                     # may raise: wrap in try/except and log
    g_playerEvents.onAccountBecomePlayer += on_player        # activate later, not inside init()
def on_player():
    result = fw.activate(NAME, CONTEXT)                       # inspect result.status, never assume ACTIVE
```
Importing DGI makes no native call. Activate after the account is a player (Hangar) so the client services exist. Always handle a non-`ACTIVE` status: your mod must keep working (without its view) when DGI or a native capability is missing.

## Hangar integration

1. `HangarPluginBackend(component, plugin_url, configure, interactive=True)`; register with `transport='hangar_plugin'`, `context='hangar'`.
2. `plugin_url` is an **ES module** in your package: `export default { plugin: async () => ({ init: async () => Component, destroy: async () => {} }) }`. It loads `dgi_runtime.js`, starts a `DGI.runtime` that owns your CSS and JS, creates a model source with `mode: 'subview'` and `marker` equal to your component name, and in `destroy` stops everything. See [`examples/hangar/gameface/hangar_plugin.js`](../examples/hangar/gameface/hangar_plugin.js).
3. `configure(channel, sink)` publishes initial data, registers `onReady` and `request_<operation>` handlers and returns a disposer.
4. The page: watch the model, send `onReady` once data arrived, take `instance_id` from the ack, send requests, match responses by `request_id` and `instance_id`.

## Experimental Battle integration

`BattleWindowBackend(component, configure=None)`, `transport='own_window'`, `context='battle'`. Activation installs session hooks; the window appears when a battle starts and the battle application is initialized, and is destroyed when it ends. Your HTML is a separate window, not part of the native battle HUD. **Experimental:** whether the window is displayed, and whether it leaves mouse and keyboard to the game, is unverified. Make the page non-interactive (`pointer-events: none`), read no gameplay data, use no timers; see [`examples/battle`](../examples/battle/README.md). You are responsible for what you show in a battle and for Fair Play compliance.

## Python and JavaScript communication

Python publishes typed envelopes (`channel.publish`); JavaScript answers with `onReady` and requests. The `payload` property keeps only the latest envelope, so keep state in the page. Validate everything that comes from JavaScript in your handlers. Details: [API, bridge protocol](API.md#bridge-protocol).

## Cleanup

In `fini()`: unsubscribe from client events, `framework.remove_view(name, owner)`, then `framework.shutdown()`. In JavaScript: dispose your owner (remove DOM nodes, handlers) and the model source on `destroy`/`unload`. Late callbacks after disposal are ignored by DGI; make yours ignore them too (see the `state['disposed']` flag in the examples).

## Multiple consumers

Several mods can use DGI at once as long as each has its own owner, component names, resource namespace and asset folder. Each mod builds its own `Framework`. Hangar plugin aliases are process-wide in the client: two mods using the same resource key are refused (`FAILED`, "Hangar alias already owned"). Never install two DGI packages (see the migration steps in the [README](../README.md#safe-migration-from-netdriftkingsgameface_pocwotmod-poc16)). Whether two DGI-using mods work together in the client is **not yet validated**.

## Troubleshooting

| Symptom | Check |
|---|---|
| `ImportError` for `driftkings_gameface` in the log | `net.driftkings.gameface.wotmod` is not in the active mods folder (or the poc package is installed instead) |
| `UNSUPPORTED` | A native API is missing in this client; read `result.reason` and the `DGI` log |
| `REFUSED` | The capability's native APIs were not all detected by `detect_client_info()` |
| `FAILED`, resource error | The declaration JSON is not packaged, or its id does not equal `R.mods.<ns>.<name>` for your resource key |
| Hangar component never appears | The user-missions widget is not mounted yet; the plugin exists only while it is |
| Page loads but shows no data | `marker` differs from the component name; `payload` still `{}`; script errors in the Gameface console |
| Request gets `stale_instance` | You sent an `instance_id` that is not the live one; take it from the latest ack |
| Request gets `unknown_command` | Handler not registered as `request_<operation>`, or the backend was created without `interactive=True` |
