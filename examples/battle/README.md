# DGI Battle Example

A separate, minimal consumer mod (`net.driftkings.gameface.example.battle`). A developer reference, not an end-user product.

**EXPERIMENTAL. Validation status: validated in a live session (pending further live consumer validation).** The generic Battle backend has never been validated in a live battle; display, input behavior and exit behavior are unverified. Only simulated-native tests exist.

## What it demonstrates

A small, non-interactive window showing "DGI Battle Example" and "Component active", plus "Python link: connected" once the optional bridge acknowledged.

1. Generic Battle component registration (`transport='own_window'`, `context='battle'`).
2. Safe activation: activation only installs battle-session hooks; DGI opens the window one tick after the battle application is initialized.
3. Native window integration through the generic `BattleWindowBackend` (an owned Gameface window, not part of the native HUD).
4. Optional minimal bridge (`configure` publishes `example.state`, acknowledges `onReady`). Omit `configure` for a fully static window.
5. Battle exit handling (DGI destroys the window and disposes the bridge when the battle ends).
6. Owner-scoped disposal (`remove_view`, `shutdown`, disposer flag).
7. Listener and resource cleanup (`unload` releases the engine handlers; no timers).

It does **not** read gameplay data, hidden information or player statistics, change mechanics, generate inputs, poll, call the network or capture input (`pointer-events: none`). Do not add any of that to a derived mod.

## Files

```text
example.json                         package identity (used by the build)
python/mod_dgi_example_battle.py     Python 2.7 client mod (init/fini)
resources/dgi.example_battle.json    layout declaration (R.mods.dgi_example_battle.battle)
gameface/battle.html                 the window document
gameface/example.js, example.css     bridge handshake (ES5) and style
```

## Build

```powershell
py -3 -B build_tools/build_examples.py
```
Output: `build/examples/net.driftkings.gameface.example.battle.wotmod` (the hangar example and `examples_manifest.json` are built too). Requires Python 2.7 (`--py2` / `DGI_PY2`).

## Install (for the future native test)

Requires `net.driftkings.gameface.wotmod` (and not the poc package). Use only a permitted test setup (for example a replay or a training room). With the game closed, copy the example `.wotmod` next to the framework package, start the game manually and enter a battle. Expected, **unconfirmed**: a small box appears near the lower right, the game's mouse and keyboard keep working, and the box disappears when the battle ends. Record any deviation; a reproducible input problem means the example must not be used.

## Remove

Close the game and delete the example `.wotmod`.
