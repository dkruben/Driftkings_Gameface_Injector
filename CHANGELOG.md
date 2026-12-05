# Changelog

All notable changes. No release date or publication is implied: `0.1.0` is a development version.

## 0.1.0 (development), consolidated framework

Replaces the proof-of-concept distribution `0.1.0-poc.16` (`net.driftkings.gameface_poc.wotmod`, 213,941 bytes, 22 entries).

### Breaking changes and migration

- **Package identity:** `net.driftkings.gameface_poc.wotmod` is replaced by `net.driftkings.gameface.wotmod`. Both provide the same Python package and runtime path and **must not coexist**. Follow the [migration steps](README.md#safe-migration-from-netdriftkingsgameface_pocwotmod-poc16).
- **Removed API:** `Framework(allow_unvalidated=...)`, `CompatibilityLayer(rules=...)`, `CapabilityRule`, `DEFAULT_RULES`, `SUPPORTED_REALMS`, `UNSUPPORTED_REALMS`, `client_validated`. The arguments were ignored; consumers that pass them only when accepted (as the frozen reference consumer does) are unaffected. Others must stop passing them.
- **No realm or version gating:** activation depends only on native capabilities. DGI no longer refuses a realm; RU / Lesta is excluded from the project scope but there is no enforcement mechanism.
- **Removed transport and context:** `results_plugin` and `results` (no backend or native contract existed).
- **Removed adapters:** `battle_probe`, `battle_panel`, `battle_topography`, `battle_telemetry` (consumer-specific; archived outside the repository), and the telemetry loaders in `adapters.natives`.
- **Battle window:** `BattleWindowBackend(component, configure=None, natives=None, collector=None)` is now a generic, **experimental** owned window with ordered disposal; focus, geometry, telemetry and replay-guard behavior of the old Battle adapters is gone.
- **`remove_view` semantics:** if cleanup fails the component stays registered and its bridge stays open so the removal can be retried; owner checks are unchanged.
- **Version:** `driftkings_gameface.__version__` is `0.1.0`; `build_info.BUILD_VERSION` is a diagnostic label.

### Fixed

- JavaScript: component names such as `constructor`, `prototype`, `__proto__`, `toString` and `hasOwnProperty` broke the loader, lifecycle and runtime maps (defect C1). They are now ordinary names (new `core/keymap.js`, ES5).

### Added

- Strict single test runner `tests/run_tests.py` (Python 3, Python 2.7, Node, build verification; missing environments fail unless `--local`).
- Standalone, deterministic build `build_tools/build.py` (framework package and `manifest.json` only) and `package_manifest.py` verification.
- Regression tests of the contracts used by the frozen reference consumer, of the generic Battle backend (simulated natives) and of the build checks.
- Two separate educational consumers, `examples/hangar` and `examples/battle`, built by `build_tools/build_examples.py` into their own packages (`net.driftkings.gameface.example.hangar`, `net.driftkings.gameface.example.battle`). Their runtime validation is pending.
- Documentation: [README](README.md), [API](docs/API.md), [integration guide](docs/INTEGRATION.md). `docs/API_DESIGN.md` is replaced by `docs/API.md`.
- One GitHub Actions workflow (`.github/workflows/ci.yml`).

- MIT `LICENSE` (Copyright (c) 2026 _DKRuben__EU). No runtime content changed by the license.

### Unchanged

The Hangar route and the contracts used by the reference consumer (`Framework`, `HangarPluginBackend`, `BridgeChannel`, `WulfModelSink`, `natives.detect_client_info`, `DGI.engineModel.createModelSource`, the runtime path `coui://gui/gameface/mods/dgi/dgi_runtime.js`).

### Not validated

Everything above was verified with simulated natives only. Runtime behavior of the consolidated package, of both examples, of the Battle window, of two DGI-using mods together and without OpenWG installed is **pending native validation**.
