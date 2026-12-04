/*
 * Driftkings System Monitor entry (ES5). Glue between the DGI JavaScript runtime and the renderer.
 * Requires window.DGI (dgi_runtime.js bundle: loader, lifecycle, runtime, domHost, engineModel).
 *
 *   DGI_SYSMON_ENTRY.start('hangar', hostWindow?) -> { status }
 *   DGI_SYSMON_ENTRY.stop(context) -> { disposed, errors }
 *
 * 'hangar' reads the model as a child view of the hangar document (subview mode).
 */
(function (root) {
    'use strict';
    var BASE = 'coui://gui/gameface/mods/dgi/hello_world/';
    var ASSETS = { styles: [BASE + 'monitor.css'], scripts: [BASE + 'monitor.js'] };
    var MODES = { hangar: 'subview' };
    var instances = {};

    function report(win, level, item) {
        var c = win.console;
        if (c && typeof c[level] === 'function') { c[level]('[DGI monitor] ' + (item && item.code || ''), item); }
    }

    function start(context, hostWindow) {
        var win = hostWindow || root;
        if (!MODES.hasOwnProperty(context)) { return { status: 'rejected', reason: 'unknown_context' }; }
        if (instances[context]) { return { status: 'duplicate' }; }
        var DGI = win.DGI;
        if (!DGI || !DGI.runtime || !DGI.domHost || !DGI.engineModel) { return { status: 'failed', reason: 'dgi_runtime_missing' }; }
        var name = 'dgi_system_monitor_' + context, host, rt, source;
        try {
            host = DGI.domHost.createDomHost(win.document, { console: win.console });
            rt = DGI.runtime.createRuntime(host);
            source = DGI.engineModel.createModelSource(win, { mode: MODES[context], marker: 'dgi_system_monitor' });
        } catch (e) {
            report(win, 'error', { code: e && e.code || 'start_failed', message: String(e && e.message || e) });
            if (rt) { rt.dispose(); }
            return { status: 'failed', reason: String(e && e.code || e) };
        }
        var inst = instances[context] = { rt: rt, source: source, name: name, win: win, inner: null };
        var r = rt.start(name, ASSETS, function (info) {
            if (info.status !== 'ready') {
                // failed or cancelled: release everything so a later start() can retry
                if (instances[context] === inst) { delete instances[context]; source.dispose(); rt.dispose(); }
                return;
            }
            // Claim first so the owner is active before the renderer subscribes (guarded callbacks).
            var owner = { dispose: function () { var i = inst.inner; inst.inner = null; if (i) { i.dispose(); } } };
            var claimed = rt.claim(name, owner);
            if (!claimed.ok) { return; }
            if (!win.DGI_SYSMON) { report(win, 'error', { code: 'renderer_missing' }); return; }
            try {
                inst.inner = win.DGI_SYSMON.create({
                    viewport: function () { return { width: win.innerWidth, height: win.innerHeight }; },
                    document: win.document, source: source, owners: rt.owners, name: name,
                    log: function (level, item) { report(win, level === 'warn' ? 'warn' : 'log', item); }
                });
                report(win, 'log', { code: 'monitor_ready', context: context });
            } catch (e) {
                report(win, 'error', { code: 'renderer_failed', message: String(e && e.message || e) });
            }
        });
        if (r.status !== 'started') {
            delete instances[context];
            source.dispose();
            rt.dispose();
            return { status: 'failed', reason: r.status };
        }
        return { status: 'started' };
    }

    function stop(context) {
        var inst = instances[context];
        if (!inst) { return { disposed: true, errors: [] }; }
        delete instances[context];
        var result = inst.rt.stop(inst.name);
        inst.source.dispose();
        inst.rt.dispose();
        return result;
    }

    root.DGI_SYSMON_ENTRY = { start: start, stop: stop, active: function (c) { return !!instances[c]; } };
}(typeof self !== 'undefined' ? self : this));
