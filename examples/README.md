# DGI examples

This directory contains consumer code and Gameface assets. Examples are
evidence-bearing demonstrations, not supported public runtime APIs.

| Example | Purpose | Status |
|---|---|---|
| [`hello_world`](hello_world/README.md) | Main experimental consumer: Hangar System Monitor and Battle-facing diagnostic assets | Runtime-validated only in the narrow Common Test scenarios documented by the project |
| [`hello_world/panel`](hello_world/panel/README.md) | Non-interactive Battle panel shown by controlled replay/Topography builds | Diagnostic-only |
| [`hello_world/probe`](hello_world/probe/README.md) | Empty owned-window probe for observing Battle app/window behavior | Diagnostic-only; no interaction |
| [`hello_world/retired`](hello_world/retired/) | Historical Hello World Battle assets retained as evidence | Not packaged; do not use as a template |

## Reading order

1. Run [`basic_usage.py`](basic_usage.py) for a minimal engine-independent API example.
2. Start with [`hello_world/README.md`](hello_world/README.md) for the consumer,
   native transports and build variants.
3. Read the framework architecture and API before copying any code:
   [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) and
   [`../docs/API_DESIGN.md`](../docs/API_DESIGN.md).
4. Check the current limitations and stabilization status:
   [`../docs/PHASE4_DGI_STABILIZATION_AUDIT.md`](../docs/PHASE4_DGI_STABILIZATION_AUDIT.md).

## Safety rules

- Battle Telemetry is disabled by default.
- Public Battle input activation is not validated and is not a safe example
  for production use.
- Diagnostic assets must not be enabled in a normal build.
- Test doubles prove code contracts, not real Gameface or World of Tanks behavior.
