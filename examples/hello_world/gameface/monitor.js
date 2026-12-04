/*
 * Driftkings System Monitor renderer (ES5). Loaded through the DGI runtime; it only registers a
 * factory. The entry script instantiates it once assets are ready.
 *
 * Payload contract (bridge envelope v1, type "monitor"):
 *   {"v":1,"seq":N,"type":"monitor","data":{"version":1,"component":"dgi_system_monitor",
 *    "context":"hangar","client":{"realm":"CT","version":"2.4.2.0"}|null,
 *    "injector":{"name":"DGI","version":"<framework>","build":"<distribution>"|null,"experimental":true}|null,
 *    "views":{"active":1}|null,"error":null|"<code>"}}
 * Ack contract (model property "ack"):
 *   {"v":1,"ack":"onReady","context":"hangar","component":"dgi_system_monitor"}
 *
 * Link state (never hard-coded): WAITING until a valid payload was rendered, onReady was sent and a
 * valid ack came back; ERROR on a rejected payload/ack, an unsendable onReady or a Python-reported
 * error; CONNECTED only after the complete handshake.
 */
(function (root) {
    'use strict';
    var COMPONENT = 'dgi_system_monitor';
    var TITLE = 'DRIFTKINGS | SYSTEM MONITOR';
    var NA = 'N/A';
    // Plain ASCII: the Gameface resource font has no arrow glyph (the arrow rendered as nothing in the real client).
    // The label is assigned through textContent, so no HTML escaping is involved.
    var LINK_LABEL = 'PYTHON <-> JS';

    // Panel size: 16 px per 1080 px of viewport height, clamped. Written only when it changes.
    var BASE_PX = 16, MIN_SCALE = 0.75, MAX_SCALE = 3;
    function scalePx(viewportHeight) {
        var h = typeof viewportHeight === 'number' && viewportHeight > 0 ? viewportHeight : 1080;
        var k = Math.min(MAX_SCALE, Math.max(MIN_SCALE, h / 1080));
        return Math.round(BASE_PX * k * 100) / 100;
    }

    function parse(text) {
        if (text === '' || text === '{}' || text === null || text === undefined) { return { ok: false, pending: true, reason: 'no_payload_yet' }; }
        var env;
        try { env = JSON.parse(text); } catch (e) { return { ok: false, reason: 'bad_json' }; }
        if (!env || env.v !== 1 || env.type !== 'monitor' || !env.data) { return { ok: false, reason: 'bad_envelope' }; }
        var d = env.data;
        if (d.version !== 1 || d.component !== COMPONENT) { return { ok: false, reason: 'bad_component' }; }
        if (d.context !== 'hangar') { return { ok: false, reason: 'wrong_context' }; }
        return { ok: true, seq: env.seq, client: d.client || null, injector: d.injector || null,
                 views: d.views || null, error: typeof d.error === 'string' && d.error ? d.error : null };
    }

    function parseAck(text) {
        if (text === '' || text === null || text === undefined) { return { ok: false, pending: true }; }
        var a;
        try { a = JSON.parse(text); } catch (e) { return { ok: false, reason: 'bad_json' }; }
        if (!a || a.v !== 1 || a.ack !== 'onReady' || a.context !== 'hangar' || a.component !== COMPONENT) { return { ok: false, reason: 'bad_ack' }; }
        return { ok: true, instanceId: typeof a.instance_id === 'string' ? a.instance_id : null };
    }

    function clientText(c) {
        if (!c || typeof c.realm !== 'string' || !c.realm) { return NA; }
        return 'World of Tanks ' + c.realm + (typeof c.version === 'string' && c.version ? ' ' + c.version : '');
    }

    function injectorText(i) {
        if (!i || typeof i.version !== 'string' || !i.version) { return NA; }
        return (typeof i.name === 'string' && i.name ? i.name : 'DGI') + ' ' + i.version + (i.experimental ? ' EXPERIMENTAL' : '');
    }

    function buildText(i) {
        if (!i || typeof i.build !== 'string' || !i.build) { return NA; }
        return 'PoC ' + i.build;
    }

    function viewsText(v) {
        if (!v || typeof v.active !== 'number' || v.active < 0 || v.active !== Math.floor(v.active)) { return NA; }
        return String(v.active);
    }

    /**
     * create(env) -> owner with dispose()/stats().
     * env = { document, source (engine model source), owners, name, log }
     */
    function create(env) {
        var doc = env.document, disposed = false;
        var panel = doc.createElement('div');
        panel.className = 'dgi-sm-panel';
        var title = doc.createElement('div');
        title.className = 'dgi-sm-title';
        title.textContent = TITLE;
        panel.appendChild(title);
        var cells = {};
        function row(key, label) {
            var r = doc.createElement('div'), l = doc.createElement('span'), v = doc.createElement('span');
            r.className = 'dgi-sm-row';
            l.className = 'dgi-sm-label';
            l.textContent = label;
            v.className = 'dgi-sm-value';
            v.textContent = NA;
            r.appendChild(l);
            r.appendChild(v);
            panel.appendChild(r);
            cells[key] = v;
        }
        row('client', 'CLIENT');
        row('injector', 'INJECTOR');
        row('build', 'BUILD');
        row('link', LINK_LABEL);
        row('views', 'LOADED VIEWS');
        row('response', 'REQUEST');
        var button = doc.createElement('button');
        button.className = 'dgi-sm-ping';
        button.textContent = 'Send ping';
        button.disabled = true;
        panel.appendChild(button);
        var instanceId = null, requestId = null, requestNumber = 0;
        var foot = doc.createElement('div');
        foot.className = 'dgi-sm-foot';
        foot.textContent = 'DGI PROOF OF CONCEPT';
        panel.appendChild(foot);
        cells.link.textContent = 'WAITING';
        cells.link.className = 'dgi-sm-value dgi-sm-state-waiting';
        var appliedPx = 0;
        function applyScale() {
            if (!panel || !panel.style) { return; }
            var px = scalePx(env.viewport ? env.viewport().height : 0);
            if (px !== appliedPx) { appliedPx = px; panel.style.fontSize = px + 'px'; }
        }
        applyScale();
        doc.body.appendChild(panel);

        var shown = { client: NA, injector: NA, build: NA, views: NA, link: 'WAITING' };
        var lastSeq = -1, readySent = false, rendered = 0, ackSeen = false, pythonError = null;
        var payloadError = null, ackError = null, readyError = false;

        function setText(key, value) {
            if (shown[key] !== value) { shown[key] = value; cells[key].textContent = value; }
        }

        function linkState() {
            if (payloadError || ackError || readyError || pythonError) { return 'ERROR'; }
            return ackSeen && readySent ? 'CONNECTED' : 'WAITING';
        }

        function renderLink() {
            var state = linkState();
            if (shown.link !== state) {
                shown.link = state;
                cells.link.textContent = state;
                cells.link.className = 'dgi-sm-value dgi-sm-state-' + state.toLowerCase();
            }
        }

        function onReply(snap) {
            var envelope;
            try { envelope = JSON.parse(snap.payload); } catch (ignore) { return false; }
            if (!envelope || envelope.v !== 1 || envelope.type !== 'hangar.response') { return false; }
            var data = envelope.data;
            if (requestId && data && data.request_id === requestId && data.instance_id === instanceId) {
                setText('response', data.ok && data.value ? String(data.value.message) : String(data.error));
                requestId = null;
                button.disabled = false;
            }
            return true;
        }

        function sendPing() {
            if (env.log) {
                env.log('info', { code: 'monitor_ping_click', instance_id: instanceId, disabled: button.disabled });
            }
            if (disposed || requestId || !instanceId) { return; }
            requestId = 'ping-' + (++requestNumber);
            button.disabled = true;
            setText('response', 'WAITING');
            if (!env.source.command('onRequest', { request: JSON.stringify({
                request_id: requestId, instance_id: instanceId, operation: 'ping',
                args: { message: 'Gameface Ping' }
            }) })) {
                requestId = null;
                setText('response', 'UNAVAILABLE');
                button.disabled = false;
            } else {
                var snap = env.source.read();
                if (snap.present) { onReply(snap); }
            }
        }
        button.addEventListener('click', sendPing);

        function onChange(snap) {
            if (disposed || !snap.present) { return; }
            applyScale();
            if (onReply(snap)) { return; }
            var p = parse(snap.payload), valid = false;
            if (p.ok) {
                valid = true;
                payloadError = null;
                pythonError = p.error;
                if (p.seq !== lastSeq) {
                    lastSeq = p.seq;
                    rendered++;
                    setText('client', clientText(p.client));
                    setText('injector', injectorText(p.injector));
                    setText('build', buildText(p.injector));
                    setText('views', viewsText(p.views));
                }
            } else if (!p.pending) {
                payloadError = p.reason;
                if (env.log) { env.log('warn', { code: 'monitor_payload_rejected', reason: p.reason }); }
            }
            var ackText = snap.ack;
            if (valid && !readySent) {
                readySent = env.source.command('onReady');
                readyError = !readySent;
                if (readyError && env.log) { env.log('warn', { code: 'monitor_ready_not_sent' }); }
                if (readySent) {
                    // The ack may already be written when the command returns; do not wait for a change event.
                    var again = env.source.read();
                    if (again.present) { ackText = again.ack; }
                }
            }
            var a = parseAck(ackText);
            if (a.ok) {
                ackSeen = true;
                ackError = null;
                instanceId = a.instanceId;
                button.disabled = !instanceId || !!requestId;
            }
            else if (!a.pending) {
                ackSeen = false;
                ackError = a.reason;
                if (env.log) { env.log('warn', { code: 'monitor_ack_rejected', reason: a.reason }); }
            }
            renderLink();
        }

        env.source.watch(env.owners.guard(env.name, onChange));

        return {
            dispose: function () {
                if (disposed) { return; }
                disposed = true;
                button.removeEventListener('click', sendPing);
                if (panel.parentNode) { panel.parentNode.removeChild(panel); }
                panel = null;
                cells = null;
            },
            stats: function () { return { rendered: rendered, readySent: readySent, connected: shown.link === 'CONNECTED', disposed: disposed }; }
        };
    }

    root.DGI_SYSMON = { COMPONENT: COMPONENT, TITLE: TITLE, LINK_LABEL: LINK_LABEL, parse: parse, parseAck: parseAck, scalePx: scalePx, create: create };
}(typeof self !== 'undefined' ? self : this));
