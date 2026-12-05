# Driftkings Gameface Injector (DGI)

**An independent Gameface integration and injection framework for World of Tanks.**

![Status](https://img.shields.io/badge/status-research%20%26%20design-orange)
![Development](https://img.shields.io/badge/development-experimental-yellow)
![Python](https://img.shields.io/badge/Python-2.7%20target-blue)
![Platform](https://img.shields.io/badge/platform-World%20of%20Tanks-red)
![License](https://img.shields.io/badge/license-TBD-lightgrey)

> **Project Status: Experimental source release**
>
> This repository contains the Python core, the native adapters and the ES5 Gameface runtime and host adapters. The **Hangar** transport (`adapters/hangar_plugin`) is the route that a reference consumer has used in a real client; the **Battle** window (`adapters/battle_window`) is **experimental** and has not been validated in a live battle. The public tests run independently of the game and use simulated natives; they do not prove behavior inside the client.

---

## 1. Overview

**Driftkings Gameface Injector (DGI)** is an independent framework project intended to provide Gameface integration, JavaScript and CSS injection, resource management, and Python-to-JavaScript communication within the World of Tanks client.

The project aims to develop a maintainable alternative to existing third-party Gameface injection frameworks, including OpenWG Gameface.

DGI is designed to operate independently, without requiring OpenWG Gameface as a runtime dependency once the necessary native integration mechanisms have been implemented and validated.

The framework will initially support the Driftkings SettingsLab project, with the longer-term objective of providing reusable integration capabilities for other World of Tanks modifications.

### Core Principles

- **Independent implementation:** original code and independently maintained architecture.
- **Native integration:** preference for supported game resources and existing WULF/Gameface interfaces.
- **Modular design:** isolated components with explicit responsibilities.
- **Compatibility:** version-aware support for Wargaming clients.
- **Lifecycle safety:** predictable initialization, cleanup, and resource ownership.
- **Performance:** minimal unnecessary processing and careful resource management.
- **Fair Play:** development within applicable Wargaming modification policies.

---

## 2. Project Goals

DGI aims to provide the following capabilities:

### Gameface Resource Integration

Register and resolve custom Gameface resources using the native resource registration mechanisms available in the World of Tanks client.

### JavaScript and CSS Loading

Provide controlled loading of custom scripts and stylesheets within appropriate Gameface contexts.

### Python ↔ JavaScript Communication

Develop a communication layer using available WULF ViewModel properties, commands, and validated Gameface integration mechanisms.

### UI Lifecycle Management

Manage the initialization, attachment, visibility, update, and disposal of custom UI components.

### Context-Aware Integration

Support appropriate interface contexts, subject to validation:

- Hangar and lobby
- Battle HUD
- Settings and independent windows
- Vehicle-related interfaces
- Battle results
- Additional supported Gameface documents

### Diagnostics

Provide structured logging and diagnostic tools to identify resource failures, missing dependencies, lifecycle errors, and compatibility issues.

---

## 3. Architecture

DGI is intended to operate between client-side Python integration code and the native Gameface/WULF environment.

```text
+---------------------------------------+
|         World of Tanks Client         |
|                                       |
|           Gameface / WULF             |
+-------------------+-------------------+
                    |
+-------------------v-------------------+
|      Driftkings Gameface Injector     |
|                                       |
|  +---------------------------------+  |
|  | Resource Registry               |  |
|  +---------------------------------+  |
|  | Injection Manager               |  |
|  +---------------------------------+  |
|  | Python / JavaScript Bridge      |  |
|  +---------------------------------+  |
|  | UI Lifecycle Manager            |  |
|  +---------------------------------+  |
|  | Context Adapters                |  |
|  +---------------------------------+  |
|  | Diagnostics & Compatibility     |  |
|  +---------------------------------+  |
+-------------------+-------------------+
                    |
+-------------------v-------------------+
|        Consumer Modifications         |
|                                       |
|        Driftkings SettingsLab         |
|          Other Future Mods            |
+---------------------------------------+
```

The architecture separates resource registration, injection mechanisms, communication, and component lifecycle management.

Each integration mechanism must be evaluated against the actual World of Tanks client implementation.

Creating a standalone Gameface view does not necessarily provide access to another native document's DOM. Such capabilities must be established through validated integration contracts rather than assumptions.

---

## 4. Repository Structure

- `src/python/driftkings_gameface/` contains the Python core and, in `adapters/`, the native integration.
- `src/gameface/` contains the JavaScript runtime, loader, lifecycle and host adapters.
- `tests/` contains the regression tests; `tests/run_tests.py` is the single entry point.
- `build_tools/build.py` builds the framework package; `build_tools/package_manifest.py` verifies it.
- [API reference](docs/API_DESIGN.md)

## 5. Core API

Use the `Framework` facade to register components and manage their lifecycles. Activation checks the native capabilities the transport needs and returns an explicit status when the transport is unavailable. Consumers receive their bridge channel through the `configure(channel, sink)` callback of the backend. See the [API reference](docs/API_DESIGN.md) for signatures and behavior.

---

## 6. Compatibility Targets

The scope is limited to Wargaming-operated World of Tanks clients. RU / Lesta (Mir Tankov) is not supported.

DGI does not keep a list of supported regions or game versions and does not decide whether a consumer mod supports a client. It detects the native capabilities its own integration needs and fails with an explicit status when they are missing. Realm and client version are available only as optional diagnostic metadata. Each consumer mod declares and validates its own supported clients.

### Runtime Requirements

The initial technical targets include:

- Python 2.7 compatibility for client-side modules where required.
- JavaScript compatibility with the embedded Gameface environment.
- WULF ViewModel integration.
- Native Gameface resource registration.
- Native capability detection (no region or game-version gates).
- Independent `.wotmod` distribution.

Gameface does not necessarily implement every modern browser API. Frontend code must be tested against the actual embedded runtime.

Consumer mods are responsible for declaring and validating the game versions they support.

---

## 7. Development Roadmap

### Phase 0 — Research and Architecture

- [x] Define project objectives.
- [x] Establish initial architecture.
- [x] Identify relevant native integration mechanisms.
- [x] Define initial compatibility targets.
- [x] Audit OpenWG Gameface integration contracts.
- [x] Map native World of Tanks resource and injection capabilities.
- [x] Document verified integration points.
- [ ] Define the minimum viable injector specification.

### Phase 1 — Core Framework

- [x] Implement the resource registry.
- [x] Implement the injection manager (orchestration only; no native backend).
- [x] Implement the Python/JavaScript bridge (engine-independent; no native sink).
- [x] Implement lifecycle management.
- [x] Implement diagnostics and error reporting.
- [x] Create unit tests (Python 3 + 2.7, Node; doubles only).
- [x] Phase 1B: read-only inspection of the installed CT Gameface packages.

### Phase 2 — Common Test Proof of Concept

- [ ] Build a minimal independent Gameface component.
- [ ] Load JavaScript and CSS through a validated native integration mechanism.
- [ ] Test ViewModel communication.
- [ ] Verify initialization and disposal.
- [ ] Validate repeated UI creation and destruction.
- [ ] Inspect game logs and runtime behavior.

### Phase 3 — Framework Integration

- [ ] Integrate DGI experimentally with Driftkings SettingsLab.
- [ ] Migrate one selected component.
- [ ] Compare behavior with the existing integration.
- [ ] Identify and resolve dependency conflicts.
- [ ] Expand supported Gameface contexts.

### Phase 4 — Testing and Compatibility

- [ ] Validate supported Wargaming clients.
- [ ] Test multiple game versions.
- [ ] Perform lifecycle and performance regression tests.
- [ ] Review compliance with Wargaming modding policies.
- [ ] Document known limitations.

### Phase 5 — Independent Distribution

- [ ] Prepare the standalone `.wotmod` package.
- [ ] Create installation and integration documentation.
- [ ] Establish versioning and release procedures.
- [ ] Publish an initial experimental release.

---

## 8. Relationship with OpenWG Gameface

OpenWG Gameface is an existing third-party integration solution used by Driftkings SettingsLab.

DGI is being developed as an independent alternative.

The project may study publicly available APIs, documentation, and observable integration behavior for interoperability and compatibility research.

However:

- DGI will have its own architecture and implementation.
- OpenWG source code will not be copied into DGI without an explicit license-compatible decision.
- Existing functionality will not be assumed to have an equivalent native implementation without verification.
- The current OpenWG dependency will remain in Driftkings SettingsLab until the relevant DGI capabilities have been validated.

The objective is technical independence, maintainability, and long-term control over the integration framework.

---

## 9. Installation

**Installation is not currently available.**

No standalone DGI release has been published.

Once implementation and validation are complete, this section will provide installation instructions, dependency requirements, and supported World of Tanks versions.

---

## 10. Testing

Run the standalone Python and JavaScript regression tests.

```powershell
python -B tests/run_tests.py
```

`tests/run_tests.py` is the single entry point and is **strict by default**: it runs the unittest suites under the current Python 3 and under Python 2.7 (`--py2` / `DGI_PY2`, default `F:\Python27\python.exe`, the interpreter the client uses), every `*.test.js` with Node (`--node` / `DGI_NODE`), and a framework build verification (build, manifest check, deterministic rebuild comparison). A missing or wrong interpreter, a skipped test or a missing build step is a failure. `python -B tests/run_tests.py --local` permits clearly reported skips for development only. It needs no game client, `build/` or `research/` data.

Build the framework package with `python build_tools/build.py` (Python 3 tool; compiles with Python 2.7). It produces only `net.driftkings.gameface.wotmod` and `manifest.json` in `build/framework/` (ignored) and needs no example, game client or native source tree. Verify a build with `python build_tools/package_manifest.py [--rebuild]`.

The planned testing strategy includes:

**Unit Testing**

Validate resource registration, state management, lifecycle behavior, and error handling without requiring a running game client.

**Integration Testing**

Verify the Python/JavaScript communication layer and the loading of Gameface assets.

**Client Validation**

Test actual behavior inside World of Tanks, initially using the Common Test client.

**Regression Testing**

Confirm that DGI does not interfere with native interfaces, unrelated modifications, or existing gameplay functionality.

Passing automated tests alone will not establish compatibility with the actual client.

---

## 11. Fair Play and Safety

DGI is intended for legitimate interface modification and customization.

The framework must respect the applicable Wargaming Fair Play Policy and modification rules.

The project does not aim to implement:

- Anti-cheat bypass mechanisms.
- Unauthorized manipulation of protected game processes.
- Gameplay automation or unfair competitive advantages.
- Hidden-information extraction beyond permitted game interfaces.
- Unauthorized modification of gameplay or server communication.

Any proposed feature with uncertain policy compatibility must be reviewed before implementation or distribution.

---

## 12. Independence and Maintenance

DGI will be developed as a separate project from Driftkings SettingsLab.

This separation is intended to provide:

- Independent versioning.
- Independent testing.
- Clear API boundaries.
- Reusable integration components.
- Controlled dependency management.
- Dedicated release and compatibility documentation.

The long-term goal is to provide a self-contained integration framework without requiring external Gameface injection libraries.

---

## 13. Contributing

The project is currently in its research and design stage.

Contributions relating to native Gameface integration, WULF interfaces, compatibility analysis, testing, and documentation may be considered as the project evolves.

Development should prioritize reproducible evidence, clear ownership of resources, and compatibility with the supported game environment.

---

## 14. License

**License: To be determined.**

A reuse license has yet to be selected.

Third-party dependencies, reference implementations, and external assets retain their respective copyrights and licensing requirements.

---

## 15. Disclaimer

Driftkings Gameface Injector is an independent community development project.

It is not affiliated with, endorsed by, or officially supported by Wargaming.

World of Tanks and related trademarks belong to their respective owners.

Use of the framework is subject to applicable game terms, modification policies, and technical compatibility requirements.

---

## 16. Project Information

- **Project:** Driftkings Gameface Injector
- **Abbreviation:** DGI
- **Developer:** dkruben
- **Repository:** https://github.com/dkruben/Driftkings_Gameface_Injector
- **Initial Status:** Research & Architecture Design
- **Primary Target:** World of Tanks PC — Wargaming clients
- **Initial Validation Environment:** Common Test

---

**Driftkings Gameface Injector**

*Independent architecture. Native integration. Full development control.*
