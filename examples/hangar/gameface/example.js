/*
 * DGI Hangar Example - the component (ES5, Gameface compatible).
 *
 * Talks to Python only through the DGI model contract:
 *   Python -> JS: JSON envelope {"v":1,"seq":n,"type":t,"data":...} in model.payload
 *   JS -> Python: model.onReady() once, model.onRequest({request: "<json>"}) per request
 *   ack:          model.ack = {"v":1,"ack":"onReady",...,"instance_id":"hangar#N"}
 * The payload property only holds the LATEST envelope, so the initial state is kept in memory.
 */
(function (root) {
    'use strict';
    var COMPONENT = 'DgiExampleHangar';

    function parse(text) {
        if (!text) { return null; }
        try { return JSON.parse(text); } catch (e) { return null; }
    }

    function create(env) {
        var doc = env.document, source = env.source;
        var requestCounter = 0, pendingId = null, instanceId = null, readySent = false, disposed = false;

        var box = doc.createElement('div');
        box.className = 'dgi-example-hangar';
        var title = doc.createElement('h1');
        var greeting = doc.createElement('p');
        var button = doc.createElement('button');
        var result = doc.createElement('p');
        title.textContent = 'DGI Hangar Example';
        greeting.textContent = '...';
        button.textContent = 'Send request';
        button.disabled = true;
        result.textContent = '';
        box.appendChild(title); box.appendChild(greeting); box.appendChild(button); box.appendChild(result);
        doc.body.appendChild(box);

        function onChange(snap) {
            if (disposed || !snap.present) { return; }
            var envelope = parse(snap.payload);
            if (envelope && envelope.v === 1 && envelope.data) {
                if (envelope.type === 'example.state' && envelope.data.component === COMPONENT) {
                    greeting.textContent = envelope.data.greeting;       // initial state from Python
                } else if (envelope.type === 'hangar.response' && envelope.data.request_id === pendingId &&
                           envelope.data.instance_id === instanceId) {   // answer to OUR request
                    pendingId = null;
                    result.textContent = envelope.data.ok ? 'Python: ' + envelope.data.value.message : 'Error: ' + envelope.data.error;
                    button.disabled = false;
                }
                if (!readySent) { readySent = source.command('onReady'); }   // tell Python the view is listening
            }
            var ack = parse(source.read().ack);
            if (ack && ack.ack === 'onReady' && typeof ack.instance_id === 'string') {
                instanceId = ack.instance_id;                                 // identity of this view instance
                button.disabled = !!pendingId;
            }
        }

        button.onclick = function () {
            if (disposed || pendingId || !instanceId) { return; }
            requestCounter += 1;
            pendingId = 'ping-' + requestCounter;
            button.disabled = true;
            result.textContent = '...';
            var sent = source.command('onRequest', { request: JSON.stringify({
                request_id: pendingId, instance_id: instanceId, operation: 'ping', args: { message: 'Ping' }
            }) });
            if (!sent) { pendingId = null; button.disabled = false; result.textContent = 'Error: request not sent'; }
        };

        source.watch(env.guard(onChange));   // the guard turns late callbacks into no-ops after disposal

        return {
            dispose: function () {
                if (disposed) { return; }
                disposed = true;
                button.onclick = null;
                if (box.parentNode) { box.parentNode.removeChild(box); }
            }
        };
    }

    root.DGI_EXAMPLE_HANGAR = { create: create };
}(typeof self !== 'undefined' ? self : this));
