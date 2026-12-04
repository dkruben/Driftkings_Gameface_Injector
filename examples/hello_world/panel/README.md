# Visible Battle panel assets (poc.12, diagnostic variant only)

`panel_battle.html` and `dgi.battle_panel.json` (and the `battle_panel*.{css,js}` files in this directory) are packaged only by
`python build_tools/build_poc.py --probe` (the `-probe` artefacts under `build/probe/`). The normal build never contains them.
The panel is static, non-interactive markup. It is opened only by the replay bootstrap and only when the three gates allow it.
See `docs/PHASE3A_POC12_VISIBLE_BATTLE_PANEL_DESIGN.md` and `docs/PHASE3A_POC12_VISIBLE_PANEL_IMPLEMENTATION.md`.
