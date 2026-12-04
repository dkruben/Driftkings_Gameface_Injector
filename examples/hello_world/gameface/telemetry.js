/*
 * Driftkings Battle Telemetry renderer (ES5). Loaded through the DGI runtime; it only registers a
 * factory. The entry script instantiates it once assets are ready.
 *
 * Payload contract (bridge envelope v1, type "telemetry"):
 *   {"v":1,"seq":N,"type":"telemetry","data":{"version":1,"component":"dgi_battle_telemetry",
 *    "context":"battle","battle_time":<int seconds>|null,"damage":<int>|null,"shots":<int>|null,
 *    "error":null|"<code>"}}
 * A null value (or an invalid one) is rendered as N/A: the renderer never invents a number.
 *
 * Performance: the DOM is built once; an update only touches the text of a cell whose displayed
 * string changed. There are no timers and no per-frame work in this file.
 */
(function (root) {
    'use strict';
    var COMPONENT = 'dgi_battle_telemetry';
    var TITLE = 'DRIFTKINGS | BATTLE TELEMETRY';
    var NA = 'N/A';

    // Panel size: 16 px per 1080 px of viewport height, clamped. Written only when it changes.
    var BASE_PX = 16, MIN_SCALE = 0.75, MAX_SCALE = 3;
    function scalePx(viewportHeight) {
        var h = typeof viewportHeight === 'number' && viewportHeight > 0 ? viewportHeight : 1080;
        var k = Math.min(MAX_SCALE, Math.max(MIN_SCALE, h / 1080));
        return Math.round(BASE_PX * k * 100) / 100;
    }
    var MAX_COUNT = 1000000000;

    function isCount(v) { return typeof v === 'number' && v >= 0 && v <= MAX_COUNT && v === Math.floor(v); }

    function parse(text) {
        if (text === '' || text === '{}' || text === null || text === undefined) { return { ok: false, pending: true, reason: 'no_payload_yet' }; }
        var env;
        try { env = JSON.parse(text); } catch (e) { return { ok: false, reason: 'bad_json' }; }
        if (!env || env.v !== 1 || env.type !== 'telemetry' || !env.data) { return { ok: false, reason: 'bad_envelope' }; }
        var d = env.data;
        if (d.version !== 1 || d.component !== COMPONENT) { return { ok: false, reason: 'bad_component' }; }
        if (d.context !== 'battle') { return { ok: false, reason: 'wrong_context' }; }
        return { ok: true, seq: env.seq, battleTime: d.battle_time, damage: d.damage, shots: d.shots };
    }

    function pad2(n) { return n < 10 ? '0' + n : String(n); }

    function timeText(seconds) {
        if (!isCount(seconds)) { return NA; }
        return pad2(Math.floor(seconds / 60)) + ':' + pad2(seconds % 60);
    }

    function countText(v) { return isCount(v) ? String(v) : NA; }

    /**
     * create(env) -> owner with dispose()/stats().
     * env = { document, source (engine model source), owners, name, log }
     */
    function create(env) {
        var doc = env.document, disposed = false;
        var panel = doc.createElement('div');
        panel.className = 'dgi-bt-panel';
        var title = doc.createElement('div');
        title.className = 'dgi-bt-title';
        title.textContent = TITLE;
        panel.appendChild(title);
        var cells = {}, shown = { time: NA, damage: NA, shots: NA };
        function row(key, label) {
            var r = doc.createElement('div'), l = doc.createElement('span'), v = doc.createElement('span');
            r.className = 'dgi-bt-row';
            l.className = 'dgi-bt-label';
            l.textContent = label;
            v.className = 'dgi-bt-value';
            v.textContent = NA;
            r.appendChild(l);
            r.appendChild(v);
            panel.appendChild(r);
            cells[key] = v;
        }
        row('time', 'BATTLE TIME');
        row('damage', 'DAMAGE');
        row('shots', 'SHOTS');
        var foot = doc.createElement('div');
        foot.className = 'dgi-bt-foot';
        foot.textContent = 'DGI BATTLE TEST';
        panel.appendChild(foot);
        var appliedPx = 0;
        function applyScale() {
            if (!panel || !panel.style) { return; }
            var px = scalePx(env.viewport ? env.viewport().height : 0);
            if (px !== appliedPx) { appliedPx = px; panel.style.fontSize = px + 'px'; }
        }
        applyScale();
        doc.body.appendChild(panel);

        var lastSeq = -1, readySent = false, rendered = 0, rejected = 0;

        function setText(key, value) {
            if (shown[key] !== value) { shown[key] = value; cells[key].textContent = value; }
        }

        function onChange(snap) {
            if (disposed || !snap.present) { return; }
            applyScale();
            var p = parse(snap.payload);
            if (p.ok) {
                if (p.seq !== lastSeq) {                       // duplicate notification of the same payload: no work
                    lastSeq = p.seq;
                    rendered++;
                    setText('time', timeText(p.battleTime));
                    setText('damage', countText(p.damage));
                    setText('shots', countText(p.shots));
                }
                if (!readySent) {
                    readySent = env.source.command('onReady');
                    if (!readySent && env.log) { env.log('warn', { code: 'telemetry_ready_not_sent' }); }
                }
            } else if (!p.pending) {
                rejected++;
                if (rejected <= 3 && env.log) { env.log('warn', { code: 'telemetry_payload_rejected', reason: p.reason }); }   // bounded diagnostics
            }
        }

        env.source.watch(env.owners.guard(env.name, onChange));

        return {
            dispose: function () {
                if (disposed) { return; }
                disposed = true;
                if (panel.parentNode) { panel.parentNode.removeChild(panel); }
                panel = null;
                cells = null;
            },
            stats: function () { return { rendered: rendered, rejected: rejected, readySent: readySent, disposed: disposed }; }
        };
    }

    root.DGI_TELEMETRY = { COMPONENT: COMPONENT, TITLE: TITLE, parse: parse, timeText: timeText, countText: countText, scalePx: scalePx, create: create };
}(typeof self !== 'undefined' ? self : this));
