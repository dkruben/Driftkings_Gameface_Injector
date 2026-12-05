# DGI Hangar Example

A separate, minimal consumer mod (`net.driftkings.gameface.example.hangar`). It is a developer reference, not an end-user product.

**Validation status: validated (Hangar route).** Only automated tests with simulated natives exist.

## What it demonstrates

Shows "DGI Hangar Example", "Hello, Gameface!" (initial state sent by Python) and a **Send request** button; the answer appears as "Python: Pong!".

1. Registration through the public `Framework` API (`python/mod_dgi_example_hangar.py`).
2. Native Gameface resource registration (`resources/dgi.example_hangar.json` -> `R.mods.dgi_example_hangar.hangar`).
3. JavaScript and CSS loading through `DGI.runtime`, which owns the assets (`gameface/hangar_plugin.js`).
4. Python-to-JavaScript initial state (`channel.publish`).
5. JavaScript-to-Python request (`onRequest`, operation `ping`).
6. Python response handling (`request_ping` handler; DGI wraps the result into `hangar.response`).
7. Request and instance identity (`request_id`, `instance_id` from the `onReady` ack).
8. Owner-scoped resources (owner `net.driftkings.gameface.example.hangar`, namespace `dgi_example_hangar`).
9. Safe disposal (disposer, `remove_view`, `shutdown`, guarded callbacks). No timers, no player data, no network.

## Files

```text
example.json                         package identity (used by the build)
python/mod_dgi_example_hangar.py     Python 2.7 client mod (init/fini)
resources/dgi.example_hangar.json    layout declaration
gameface/hangar_plugin.js            ES module loaded by the Hangar widget
gameface/example.js, example.css     the component (ES5) and its style
```

## Build

```powershell
py -3 -B build_tools/build_examples.py
```
Output: `build/examples/net.driftkings.gameface.example.hangar.wotmod` (and the battle example plus `examples_manifest.json`). Requires Python 2.7 (`--py2` / `DGI_PY2`). The package contains no DGI code.

## Install (for the future native test)

Requires the DGI framework package `net.driftkings.gameface.wotmod` (and **not** `net.driftkings.gameface_poc.wotmod`). With the game closed, copy the example `.wotmod` next to it in the game's `mods/<game version>/` folder, then start the game manually and open the Hangar. Expected: the box appears in the Hangar; the button answers "Python: Pong!"; the `DGI/ExampleHangar` log lines report `view ready` and `activate ... ACTIVE`. If a native API is missing the log reports `UNSUPPORTED` or `REFUSED` and nothing is shown.

## Remove

Close the game and delete the example `.wotmod`. Nothing else is left behind (the DGI framework is independent).
