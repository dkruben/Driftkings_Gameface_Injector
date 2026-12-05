'use strict';
// The example scripts (examples/*/gameface) run against fake DGI sources and a tiny fake DOM. This proves their logic
// (state, ready, request/response, disposal) and that they stay ES5; it does NOT prove anything in a real Gameface view.
var assert = require('assert');
var fs = require('fs');
var path = require('path');
var vm = require('vm');

var ROOT = path.join(__dirname, '..', '..');
function read(rel) { return fs.readFileSync(path.join(ROOT, rel), 'utf8'); }

// -- ES5 guard: no arrow functions, let/const, template literals or classes in the Gameface scripts.
['examples/hangar/gameface/example.js', 'examples/battle/gameface/example.js'].forEach(function (rel) {
    var code = read(rel).replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
    assert(!/=>|\blet\b|\bconst\b|`|\bclass\b/.test(code), rel + ' must stay ES5');
});

function node(tag) {
    var n = { tag: tag, children: [], className: '', textContent: '', disabled: false, onclick: null, parentNode: null, id: '' };
    n.appendChild = function (c) { c.parentNode = n; n.children.push(c); return c; };
    n.removeChild = function (c) { n.children.splice(n.children.indexOf(c), 1); c.parentNode = null; };
    return n;
}

function fakeSource(initial) {
    var listener = null, commands = [], state = { present: true, payload: initial || '', ack: '' };
    return {
        state: state, commands: commands,
        watch: function (fn) { listener = fn; fn(state); },
        read: function () { return state; },
        command: function (name, arg) { commands.push({ name: name, arg: arg }); return true; },
        push: function (patch) { for (var k in patch) { state[k] = patch[k]; } listener(state); }
    };
}
function envelope(type, data, seq) { return JSON.stringify({ v: 1, seq: seq || 1, type: type, data: data }); }

// -- Hangar example
(function () {
    var doc = { body: node('body'), createElement: node };
    var sandbox = { document: doc };
    sandbox.self = sandbox;
    vm.runInNewContext(read('examples/hangar/gameface/example.js'), sandbox);
    var source = fakeSource(envelope('example.state', { component: 'DgiExampleHangar', greeting: 'Hello, Gameface!' }));
    var owner = sandbox.DGI_EXAMPLE_HANGAR.create({ document: doc, source: source, guard: function (fn) { return fn; } });
    var box = doc.body.children[0];
    assert.strictEqual(box.children[0].textContent, 'DGI Hangar Example');
    assert.strictEqual(box.children[1].textContent, 'Hello, Gameface!');            // initial state from Python
    assert.deepStrictEqual(source.commands.map(function (c) { return c.name; }), ['onReady']);
    var button = box.children[2], result = box.children[3];
    assert.strictEqual(button.disabled, true);                                      // no identity yet: no request possible
    source.push({ ack: JSON.stringify({ v: 1, ack: 'onReady', instance_id: 'hangar#7' }) });
    assert.strictEqual(button.disabled, false);
    button.onclick();
    var sent = JSON.parse(source.commands[1].arg.request);
    assert.strictEqual(source.commands[1].name, 'onRequest');
    assert.deepStrictEqual(sent, { request_id: 'ping-1', instance_id: 'hangar#7', operation: 'ping', args: { message: 'Ping' } });
    assert.strictEqual(button.disabled, true);                                      // one request at a time
    source.push({ payload: envelope('hangar.response', { request_id: 'other', instance_id: 'hangar#7', ok: true, value: { message: 'x' } }, 2) });
    assert.strictEqual(result.textContent, '...');                                  // a foreign response is ignored
    source.push({ payload: envelope('hangar.response', { request_id: 'ping-1', instance_id: 'hangar#7', ok: true, value: { message: 'Pong!' } }, 3) });
    assert.strictEqual(result.textContent, 'Python: Pong!');
    assert.strictEqual(button.disabled, false);
    owner.dispose();
    owner.dispose();
    assert.strictEqual(doc.body.children.length, 0);                                // DOM removed
    assert.strictEqual(button.onclick, null);                                       // handler released
})();

// -- Battle example
(function () {
    var link = node('div'), listeners = {}, started = [];
    var source = fakeSource(envelope('example.state', { component: 'DgiExampleBattle', status: 'active' }));
    var disposed = 0;
    source.dispose = function () { disposed += 1; };
    var sandbox = {
        document: { getElementById: function (id) { return id === 'dgi-link' ? link : null; } },
        addEventListener: function (name, fn) { listeners[name] = fn; },
        DGI: { engineModel: { createModelSource: function (root, options) { started.push(options); return source; } } }
    };
    sandbox.self = sandbox;
    vm.runInNewContext(read('examples/battle/gameface/example.js'), sandbox);
    assert.strictEqual(JSON.stringify(started), JSON.stringify([{ mode: 'root', marker: 'DgiExampleBattle' }]));
    assert.deepStrictEqual(source.commands.map(function (c) { return c.name; }), ['onReady']);
    source.push({ ack: JSON.stringify({ v: 1, ack: 'onReady', instance_id: 'battle#2' }) });
    assert.strictEqual(link.textContent, 'Python link: connected');
    listeners.unload();
    listeners.unload();
    assert.strictEqual(disposed, 1);                                                // handlers released once on window unload
    // Without the framework bundle the page keeps its static text and does not throw.
    var bare = { document: sandbox.document, addEventListener: function () {} };
    bare.self = bare;
    vm.runInNewContext(read('examples/battle/gameface/example.js'), bare);
})();

console.log('examples.test.js OK');
