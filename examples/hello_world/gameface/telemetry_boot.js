/* Driftkings Battle Telemetry - owned battle window boot (ES5): starts the 'battle' component and disposes it on unload. */
(function (root) {
    'use strict';
    var entry = root.DGI_TELEMETRY_ENTRY;
    if (!entry) { if (root.console) { root.console.error('[DGI telemetry] entry script missing'); } return; }

    function begin() {
        var engine = root.engine;
        if (engine && engine.whenReady && typeof engine.whenReady.then === 'function') {
            engine.whenReady.then(function () { entry.start('battle'); });
        } else {
            entry.start('battle');
        }
    }

    root.addEventListener('unload', function () { entry.stop('battle'); });
    begin();
}(typeof self !== 'undefined' ? self : this));
