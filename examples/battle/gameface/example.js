/*
 * DGI Battle Example - owned window script (ES5, Gameface compatible).
 *
 * The visible text is static ("Component active"). The only dynamic part is the optional bridge: when the
 * Python model of this window is found and acknowledges onReady, the last line shows "connected".
 * No timers and no polling: it reacts to model change events only. It never reads gameplay data.
 */
(function (root) {
    'use strict';
    var COMPONENT = 'DgiExampleBattle';
    var source = null;

    function parse(text) {
        if (!text) { return null; }
        try { return JSON.parse(text); } catch (e) { return null; }
    }

    function stop() {
        if (source) { source.dispose(); source = null; }       // removes the engine event handlers
    }

    function start() {
        var DGI = root.DGI;
        if (!DGI || !DGI.engineModel) { return; }               // framework bundle missing: keep the static text only
        var link = root.document.getElementById('dgi-link');
        var readySent = false;
        // 'root': the model is the document's own root model (owned window route).
        source = DGI.engineModel.createModelSource(root, { mode: 'root', marker: COMPONENT });
        source.watch(function (snap) {
            if (!snap.present) { return; }
            var envelope = parse(snap.payload);                 // the initial payload is '{}' until Python publishes
            if (!readySent && envelope && envelope.v === 1) { readySent = source.command('onReady'); }
            var ack = parse(source.read().ack);
            if (ack && ack.ack === 'onReady' && link) { link.textContent = 'Python link: connected'; }
        });
    }

    root.addEventListener('unload', stop);                      // the window is destroyed on battle exit: release handlers
    if (root.engine && root.engine.whenReady && typeof root.engine.whenReady.then === 'function') {
        root.engine.whenReady.then(start);
    } else {
        start();
    }
}(typeof self !== 'undefined' ? self : this));
