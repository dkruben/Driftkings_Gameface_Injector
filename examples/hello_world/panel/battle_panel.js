/*
 * Driftkings Battle UI Test panel renderer (ES5) - poc.12 DIAGNOSTIC replay build only.
 *
 * It ADOPTS the static markup of panel_battle.html (ids dgi-bp-*); it creates no interactive element and registers no
 * mouse/keyboard/pointer/touch/wheel listener and no timer. The only listener it adds is `resize` (an event, not a poll).
 *
 * Display states (never hard-coded):
 *   DOC     LOADING (static HTML default: this script did not run)  ->  READY (this script ran and adopted the markup)
 *   BRIDGE  WAITING  JS is initialised, the handshake is not complete
 *           CONNECTED only after the FULL round trip: payload -> onReady -> ack "onReady" -> onAckSeen -> ack "confirmed"
 *           ERROR    a confirmed error (bad payload/ack, missing capability, unsendable command, Python-reported error)
 *
 * Payload (bridge envelope v1, type "panel"):
 *   {"v":1,"seq":N,"type":"panel","data":{"version":1,"component":"dgi_battle_panel","context":"battle","instance":"battle#3",
 *    "injector":{"name":"DGI","version":"...","build":"0.1.0-poc.12-probe","experimental":true}|null,
 *    "mode":"replay_diagnostic","error":null|"<code>"}}
 * Ack (model property "ack"), one per step, always bound to the instance:
 *   {"v":1,"ack":"onReady"|"confirmed","context":"battle","component":"dgi_battle_panel","instance":"battle#3"}
 * Messages of another instance (obsolete or stale) are ignored and counted; they never change the state.
 */
(function (root) {
    'use strict';
    var COMPONENT = 'dgi_battle_panel', CONTEXT = 'battle', PAYLOAD_TYPE = 'panel';
    var NA = '--';
    var BASE_PX = 16, MIN_SCALE = 0.75, MAX_SCALE = 1.5, DEFAULT_HEIGHT = 1080, COMPACT_BELOW = 720;

    // A viewport that is not available (0, NaN, missing) is NOT treated as a real size: the approved fallback (1080) is used.
    function viewportHeight(h) { return typeof h === 'number' && h > 0 && h === h && h !== Infinity ? h : 0; }
    function scalePx(h) {
        var v = viewportHeight(h) || DEFAULT_HEIGHT;
        var k = Math.min(MAX_SCALE, Math.max(MIN_SCALE, v / DEFAULT_HEIGHT));
        return Math.round(BASE_PX * k * 100) / 100;
    }
    function isCompact(h) { var v = viewportHeight(h); return v > 0 && v < COMPACT_BELOW; }

    function parse(text) {
        if (text === '' || text === '{}' || text === null || text === undefined) { return { ok: false, pending: true, reason: 'no_payload_yet' }; }
        var env;
        try { env = JSON.parse(text); } catch (e) { return { ok: false, reason: 'bad_json' }; }
        if (!env || env.v !== 1 || env.type !== PAYLOAD_TYPE || !env.data) { return { ok: false, reason: 'bad_envelope' }; }
        var d = env.data;
        if (d.version !== 1 || d.component !== COMPONENT) { return { ok: false, reason: 'bad_component' }; }
        if (d.context !== CONTEXT) { return { ok: false, reason: 'wrong_context' }; }
        if (typeof d.instance !== 'string' || !d.instance) { return { ok: false, reason: 'no_instance' }; }
        return { ok: true, seq: env.seq, instance: d.instance, injector: d.injector || null,
                 error: typeof d.error === 'string' && d.error ? d.error : null };
    }

    function parseAck(text) {
        if (text === '' || text === null || text === undefined) { return { ok: false, pending: true }; }
        var a;
        try { a = JSON.parse(text); } catch (e) { return { ok: false, reason: 'bad_json' }; }
        if (!a || a.v !== 1 || a.context !== CONTEXT || a.component !== COMPONENT || (a.ack !== 'onReady' && a.ack !== 'confirmed')) {
            return { ok: false, reason: 'bad_ack' };
        }
        if (typeof a.instance !== 'string' || !a.instance) { return { ok: false, reason: 'bad_ack' }; }
        return { ok: true, kind: a.ack, instance: a.instance };
    }

    function buildText(i) { return i && typeof i.build === 'string' && i.build ? i.build : NA; }

    /**
     * create(env) -> { dispose(), stats() }
     * env = { document, source (engine model source or null), fatal (reason string when source is null), viewport(), window, log }
     */
    function create(env) {
        var doc = env.document, win = env.window || null, disposed = false;
        var panel = doc.getElementById('dgi-bp-panel');
        var cells = { doc: doc.getElementById('dgi-bp-doc'), bridge: doc.getElementById('dgi-bp-bridge'), build: doc.getElementById('dgi-bp-build') };
        if (!panel || !cells.doc || !cells.bridge || !cells.build) {
            var e = new Error('panel markup missing'); e.code = 'panel_markup_missing'; throw e;
        }
        var shown = { doc: null, bridge: null, build: null, px: 0, compact: null };
        var instance = null, lastSeq = -1, readySent = false, ackSeenSent = false, confirmed = false;
        var payloadError = null, ackError = null, commandError = null, pythonError = null;
        var fatalError = env.source ? null : (env.fatal || 'model_source_unavailable');
        var counts = { ignoredPayloads: 0, ignoredAcks: 0, duplicateAcks: 0, rendered: 0 };

        function log(level, code, extra) { if (env.log) { env.log(level, { code: code, detail: extra || null }); } }

        function setDoc(value) {
            if (shown.doc !== value) { shown.doc = value; cells.doc.textContent = value; cells.doc.className = 'dgi-bp-value dgi-bp-state-' + value.toLowerCase(); }
        }
        function linkState() {
            if (fatalError || payloadError || ackError || commandError || pythonError) { return 'ERROR'; }
            return confirmed ? 'CONNECTED' : 'WAITING';
        }
        function renderBridge() {
            var s = linkState();
            if (shown.bridge !== s) { shown.bridge = s; cells.bridge.textContent = s; cells.bridge.className = 'dgi-bp-value dgi-bp-state-' + s.toLowerCase(); }
        }
        function setBuild(value) { if (shown.build !== value) { shown.build = value; cells.build.textContent = value; } }
        function applyScale() {
            var h = env.viewport ? env.viewport().height : 0;
            var px = scalePx(h), compact = isCompact(h);
            if (px !== shown.px) { shown.px = px; panel.style.fontSize = px + 'px'; }
            if (compact !== shown.compact) { shown.compact = compact; panel.className = compact ? 'dgi-bp-panel dgi-bp-compact' : 'dgi-bp-panel'; }
        }

        function handleAck(text, depth) {
            var a = parseAck(text);
            if (a.pending) { return; }
            if (!a.ok) { ackError = a.reason; log('warn', 'panel_ack_rejected', a.reason); return; }
            if (instance === null || a.instance !== instance) { counts.ignoredAcks++; return; }       // obsolete instance
            if (a.kind === 'onReady') {
                if (!readySent) { ackError = 'bad_sequence'; return; }
                if (ackSeenSent) { counts.duplicateAcks++; return; }                                   // duplicate ack: no effect
                ackSeenSent = env.source.command('onAckSeen');
                if (!ackSeenSent) { commandError = 'ack_seen_not_sent'; log('warn', 'panel_ack_seen_not_sent'); return; }
                if (depth < 2) { var again = env.source.read(); if (again.present) { handleAck(again.ack, depth + 1); } }
            } else {
                if (!ackSeenSent) { ackError = 'bad_sequence'; return; }
                if (confirmed) { counts.duplicateAcks++; return; }
                confirmed = true;
            }
        }

        function onChange(snap) {
            if (disposed || !snap.present) { return; }
            applyScale();
            var p = parse(snap.payload), again;
            if (p.ok) {
                if (instance === null) { instance = p.instance; }
                if (p.instance !== instance) { counts.ignoredPayloads++; }                              // obsolete instance
                else {
                    payloadError = null;
                    pythonError = p.error;
                    if (p.seq !== lastSeq) { lastSeq = p.seq; counts.rendered++; setBuild(buildText(p.injector)); }
                    if (!readySent && !commandError) {
                        readySent = env.source.command('onReady');
                        if (!readySent) { commandError = 'ready_not_sent'; log('warn', 'panel_ready_not_sent'); }
                        else { again = env.source.read(); if (again.present) { handleAck(again.ack, 0); } }
                    }
                }
            } else if (!p.pending) {
                payloadError = p.reason;
                log('warn', 'panel_payload_rejected', p.reason);
            }
            if (readySent) { handleAck(snap.ack, 0); }
            renderBridge();
        }

        function onResize() { if (!disposed) { applyScale(); } }

        applyScale();
        setDoc('READY');                       // this script ran and adopted the markup: independent of the bridge
        if (fatalError) { log('warn', 'panel_bridge_unavailable', fatalError); }
        else {
            try { env.source.watch(onChange); }
            catch (err) { fatalError = 'watch_failed'; log('warn', 'panel_watch_failed', String(err && err.message || err)); }
        }
        renderBridge();
        if (win && typeof win.addEventListener === 'function') { win.addEventListener('resize', onResize); }

        return {
            dispose: function () {
                if (disposed) { return; }
                disposed = true;
                if (win && typeof win.removeEventListener === 'function') { win.removeEventListener('resize', onResize); }
            },
            stats: function () {
                return { doc: shown.doc, bridge: shown.bridge, instance: instance, readySent: readySent, ackSeenSent: ackSeenSent,
                         confirmed: confirmed, ignoredPayloads: counts.ignoredPayloads, ignoredAcks: counts.ignoredAcks,
                         duplicateAcks: counts.duplicateAcks, rendered: counts.rendered, disposed: disposed };
            }
        };
    }

    root.DGI_BATTLE_PANEL = { COMPONENT: COMPONENT, parse: parse, parseAck: parseAck, scalePx: scalePx, isCompact: isCompact, create: create };
}(typeof self !== 'undefined' ? self : this));
