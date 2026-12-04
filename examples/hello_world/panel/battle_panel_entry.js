/*
 * Driftkings Battle UI Test entry (ES5): glue between the DGI runtime (window.DGI.engineModel) and the renderer.
 *   DGI_BATTLE_PANEL_ENTRY.start(hostWindow?) -> { status }     DGI_BATTLE_PANEL_ENTRY.stop() -> { disposed }
 * If the runtime or the model source is unavailable the renderer still starts (DOC READY) and shows BRIDGE ERROR.
 */
(function (root) {
    'use strict';
    var inst = null;

    function report(win, level, item) {
        var c = win.console;
        if (c && typeof c[level] === 'function') { c[level]('[DGI battle panel] ' + (item && item.code || ''), item); }
    }

    function start(hostWindow) {
        var win = hostWindow || root;
        if (inst) { return { status: 'duplicate' }; }
        if (!win.DGI_BATTLE_PANEL) { return { status: 'failed', reason: 'renderer_missing' }; }
        var source = null, fatal = null;
        var DGI = win.DGI;
        if (!DGI || !DGI.engineModel) { fatal = 'dgi_runtime_missing'; }
        else {
            try { source = DGI.engineModel.createModelSource(win, { mode: 'root', marker: 'dgi_battle_panel' }); }
            catch (err) { fatal = 'model_source_unavailable'; }
        }
        try {
            var renderer = win.DGI_BATTLE_PANEL.create({
                document: win.document, window: win, source: source, fatal: fatal,
                viewport: function () { return { width: win.innerWidth, height: win.innerHeight }; },
                log: function (level, item) { report(win, level === 'warn' ? 'warn' : 'log', item); }
            });
            inst = { renderer: renderer, source: source };
        } catch (err2) {
            if (source) { source.dispose(); }
            report(win, 'error', { code: String(err2 && err2.code || 'renderer_failed') });
            return { status: 'failed', reason: String(err2 && err2.code || 'renderer_failed') };
        }
        return { status: 'started' };
    }

    function stop() {
        var i = inst;
        if (!i) { return { disposed: true }; }
        inst = null;
        i.renderer.dispose();
        if (i.source) { i.source.dispose(); }
        return { disposed: true };
    }

    root.DGI_BATTLE_PANEL_ENTRY = { start: start, stop: stop, active: function () { return !!inst; } };
}(typeof self !== 'undefined' ? self : this));
