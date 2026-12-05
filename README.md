# Driftkings Gameface Injector (DGI)

**A small, independent Gameface integration framework for World of Tanks client mods.**

> **Status: experimental, `0.1.0` (development).** Not released. The Hangar route is the one a reference consumer has used in a real client. The Battle window is **experimental and has been validated in a live session**. Automated tests use simulated natives and do not prove behavior inside the game. Runtime validation of this consolidated build and of both examples is **completed (Stage 4)**.

## What DGI is

DGI is responsible for **native integration, resource ownership, lifecycle and Python-to-JavaScript communication**. A consumer mod supplies its own Gameface page and Python logic; DGI gives it a registry with owners, a native view (Hangar plugin or Battle window), a message bridge with request/response, and ordered disposal. DGI does not decide whether a consumer mod supports a given game client: **each consumer mod is responsible for its own compatibility and behavior.**

## Scope

- Wargaming-operated World of Tanks PC clients that expose the native APIs DGI needs. DGI detects those **native capabilities** and reports `UNSUPPORTED` or `REFUSED` when they are missing. There are no regional profiles, no game-version allow-lists and no compatibility matrices. General compatibility with all clients is **not** claimed.
- **RU / Lesta / Mir Tankov is explicitly excluded** from the project's support and distribution scope. No enforcement mechanism exists; the exclusion is a scope statement.
- DGI contains no monitoring, no gameplay telemetry, no network access and no runtime update service. It does not touch gameplay, inputs or server communication.

## Architecture

```text
consumer mod (Python 2.7 + Gameface page)
   Framework facade ── Registry (owners) ── InjectionManager ── LifecycleManager
                             │                    │
                      CompatibilityLayer     Backends (native adapters)
                      (capability probe)      ├─ HangarPluginBackend   user-missions plugin in the Hangar
                                              └─ BattleWindowBackend   owned Gameface window in a battle (experimental)
   BridgeChannel + WulfModelSink  ⇄  DGI JavaScript runtime (dgi_runtime.js: loader, lifecycle, runtime, domHost, engineModel)
```

`src/python/driftkings_gameface/` holds the Python framework, `src/gameface/` the ES5 runtime. Details: [docs/API.md](docs/API.md).

## Requirements

- Runtime: a World of Tanks client that provides the native APIs listed in [docs/API.md](docs/API.md#native-capabilities). Nothing else; DGI has no dependency on other mods. Coexistence with OpenWG Gameface was observed during earlier consumer validation, but **independence from OpenWG at runtime has not been validated** and is not claimed.
- Development: Python 3 (build and tests), **Python 2.7.18** (compiles the client bytecode; the client uses 2.7), Node.js (JavaScript tests). Nothing is downloaded or installed by the tools.

## Installation

DGI is not published. For a local test, build it (below) and copy `build/framework/net.driftkings.gameface.wotmod` into the game's `mods/<game version>/` folder. Mods that use DGI require it; the examples in this repository are separate packages.

### Safe migration from `net.driftkings.gameface_poc.wotmod` (poc.16)

`net.driftkings.gameface_poc.wotmod` and `net.driftkings.gameface.wotmod` provide the same Python package (`driftkings_gameface`) and the same runtime path, so **they must never be installed together**.

1. Close the game.
2. Locate the old package (`net.driftkings.gameface_poc.wotmod`) in the active mod folders (`mods/<version>/` and `res_mods/`).
3. Keep a rollback copy of it outside the game folder.
4. Remove the old package from the active mod-loading folders.
5. Install `net.driftkings.gameface.wotmod`.
6. Verify that exactly one DGI package remains (`net.driftkings.gameface.wotmod`).
7. Start the game manually.
8. To go back: close the game, **remove the new package first**, then restore the old one.

There is no automatic migration or installer. Consumer mods written for poc.16 should still work with the Python names they used, but see the breaking changes in the [changelog](CHANGELOG.md).

## Quick start

```python
from driftkings_gameface import Framework
from driftkings_gameface.adapters import natives
from driftkings_gameface.adapters.hangar_plugin import HangarPluginBackend

client = natives.detect_client_info()
backend = HangarPluginBackend('MyComponent', 'coui://gui/gameface/mods/my_mod/plugin.js', configure, interactive=True)
framework = Framework(client, backends={'hangar_plugin': backend})
framework.register_view('MyComponent', 'my.mod.id', 'hangar', 'mods/my_mod/hangar', transport='hangar_plugin')
result = framework.activate('MyComponent', 'hangar')      # result.status: ACTIVE | UNSUPPORTED | REFUSED | ...
```

Complete, working references: [examples/hangar](examples/hangar/README.md) and [examples/battle](examples/battle/README.md). Integration guide: [docs/INTEGRATION.md](docs/INTEGRATION.md).

## Build and test

```powershell
py -3 -B tests/run_tests.py              # strict: Python 3, Python 2.7, Node, framework + example build verification
py -3 -B tests/run_tests.py --local      # development only: missing environments are reported as SKIPPED
py -3 -B build_tools/build.py            # framework -> build/framework/net.driftkings.gameface.wotmod + manifest.json
py -3 -B build_tools/package_manifest.py # verify the framework build and its manifest
py -3 -B build_tools/build_examples.py   # examples -> build/examples/*.wotmod + examples_manifest.json
```

Locate interpreters with `--py2` / `DGI_PY2` (default `F:\Python27\python.exe`) and `--node` / `DGI_NODE`. `build/` is ignored by Git; no package is stored in the repository. The framework build never reads `examples/`.

## Documentation

- [docs/API.md](docs/API.md): public API, bridge protocol, capabilities, ownership, lifecycle, errors.
- [docs/INTEGRATION.md](docs/INTEGRATION.md): how to build a consumer mod, multiple consumers, troubleshooting.
- [examples/hangar](examples/hangar/README.md), [examples/battle](examples/battle/README.md): two separate educational consumers.
- [CHANGELOG.md](CHANGELOG.md).

## Known limitations

- Not validated in a real client in this consolidated form: Hangar route, both examples, OpenWG-free operation, two DGI-using mods together.
- Battle window: experimental. Display, input transparency and exit behavior are unverified.
- The client offers no unregister call for Hangar plugin classes; DGI disables the plugin but the class stays registered for the process lifetime.
- DGI cannot inject into another native Gameface document's DOM; a consumer gets its own view.
- Gameface does not implement every browser API; scripts must be ES5 and tested in the embedded runtime.

## Fair play

DGI is meant for legitimate interface modification. It provides no anti-cheat bypass, no gameplay automation, no hidden-information access and no server communication changes. Consumer mods remain responsible for respecting the applicable Wargaming rules.

## License

DGI is released under the [MIT License](LICENSE), Copyright (c) 2026 _DKRuben__EU. The owner has confirmed the rights needed to license the DGI source, including the reconstructed adapters, under MIT. The license covers DGI-owned code only; it does not override third-party rights or the World of Tanks terms of use.

OpenWG Gameface (MIT, Copyright 2024-2026 Andrii Andruschyshyn, <https://gitlab.com/openwg/wot.gameface>, tag `v1.2.2`, commit `ca0d87251e68aec578d2bf3356c004236a5e406b`) is used only as a technical reference for interfaces. No OpenWG code is part of DGI and OpenWG is not a runtime dependency, so no OpenWG notice needs to be reproduced; if OpenWG code is ever incorporated, its copyright and permission notice must be preserved.

Python files reconstructed from compiled bytecode keep their provenance headers.

## Disclaimer

DGI is an independent community project, not affiliated with, endorsed by or supported by Wargaming. World of Tanks and related trademarks belong to their respective owners.
