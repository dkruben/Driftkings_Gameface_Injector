# DGI Hello World (experimental)

This is the main consumer example for DGI. It demonstrates framework
registration, a native Hangar plugin, Gameface rendering and a Python/JavaScript
bridge. It is also a diagnostic build: Battle-facing assets are controlled by
separate, fail-closed gates.

## Components

| Component | Transport | Purpose | Activation status |
|---|---|---|---|
| `dgi_system_monitor` | Hangar user-missions plugin | Shows client, DGI and Python/JS bridge status | Narrow runtime validation exists |
| `dgi_battle_input_probe` | Owned Battle window | Observational window used by controlled replay diagnostics | Diagnostic build only |
| `dgi_battle_panel` | Owned Battle window | Non-interactive visible panel | Diagnostic build only |
| `dgi_battle_topography_panel` | Owned Battle window | Topography-specific diagnostic panel | Diagnostic build only; runtime evidence limited to controlled sessions |
| `dgi_battle_telemetry` | Owned Battle window | Battle time/damage; shots remain unavailable | Disabled; activation NO-GO |

Public Battle input safety is not established. Do not treat the Battle window
implementations as templates for interactive controls.

## Source layout

| Path | Responsibility |
|---|---|
| `python/mod_dgi_hello_world.py` | Experimental consumer entry point and activation policy |
| `gameface/monitor.*` | Hangar System Monitor renderer |
| `gameface/monitor_entry.js` | Monitor runtime and engine-model bootstrap |
| `gameface/hangar_plugin.js` | Native Hangar plugin entry module |
| `gameface/telemetry.*` | Disabled Battle Telemetry renderer |
| `gameface/telemetry_entry.js` | Telemetry document entry |
| `gameface/telemetry_battle.html` | Telemetry document |
| `panel/` | Controlled visible-panel assets |
| `probe/` | Controlled empty-window probe assets |
| `retired/` | Historical assets, retained but not packaged |

The normal build is created with:

```powershell
python build_tools/build_poc.py
```

The diagnostic builds and their separate authorization requirements are
implemented by `--probe` and `--g4b-topography`.

## Evidence and limits

- The example needs `net.driftkings.gameface_poc.wotmod`.
- It does not depend on OpenWG or Driftkings SettingsLab.
- Resource declarations, lifecycle behavior and payload contracts are covered
  by simulated-native tests.
- A passing local test suite does not establish client compatibility.
- Installation and runtime validation require the CT plans and a manual gate
  review; see [`../../docs/CT_VALIDATION_PLAN.md`](../../docs/CT_VALIDATION_PLAN.md).
- Known architecture debt and safety boundaries are recorded in
  [`../../docs/PHASE4_DGI_STABILIZATION_AUDIT.md`](../../docs/PHASE4_DGI_STABILIZATION_AUDIT.md).
