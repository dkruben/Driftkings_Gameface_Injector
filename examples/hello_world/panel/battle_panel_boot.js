/* Driftkings Battle UI Test boot (ES5): starts the panel once the engine is ready and stops it on unload. No timers. */
(function (root) {
    'use strict';
    var entry = root.DGI_BATTLE_PANEL_ENTRY;
    if (!entry) { if (root.console) { root.console.error('[DGI battle panel] entry script missing'); } return; }

    function begin() {
        var engine = root.engine;
        if (engine && engine.whenReady && typeof engine.whenReady.then === 'function') {
            engine.whenReady.then(function () { entry.start(); });
        } else {
            entry.start();
        }
    }

    root.addEventListener('unload', function () { entry.stop(); });
    begin();
}(typeof self !== 'undefined' ? self : this));
