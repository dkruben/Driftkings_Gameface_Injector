'use strict';
// Contract of the packaged runtime bundle (dgi_runtime.js) as consumed by Gameface documents (the frozen DSS page
// uses window.DGI.engineModel.createModelSource and the bundle path coui://gui/gameface/mods/dgi/dgi_runtime.js).
var assert = require('assert');
var fs = require('fs');
var path = require('path');
var vm = require('vm');

var ROOT = path.join(__dirname, '..', '..');
var build = fs.readFileSync(path.join(ROOT, 'build_tools', 'build.py'), 'utf8');
var order = /BUNDLE_ORDER = \[([^\]]*)\]/.exec(build)[1].match(/'[^']+'/g).map(function (s) { return s.slice(1, -1); });
assert(order.length >= 6 && order[0] === 'core/keymap.js');
var bundle = order.map(function (rel) { return fs.readFileSync(path.join(ROOT, 'src', 'gameface', rel), 'utf8'); }).join('\n');

var sandbox = {};
sandbox.self = sandbox;
vm.runInNewContext(bundle, sandbox);   // a bare script: no `module`, so every part registers itself on self.DGI
['keymap', 'loader', 'lifecycle', 'runtime', 'domHost', 'engineModel'].forEach(function (name) {
    assert(sandbox.DGI && sandbox.DGI[name], 'DGI.' + name + ' missing from the bundle');
});
assert.strictEqual(typeof sandbox.DGI.runtime.createRuntime, 'function');
assert.strictEqual(typeof sandbox.DGI.engineModel.createModelSource, 'function');

function fakeEnvironment(model, resId) {
    var handlers = [], callbacks = [], removedCallbacks = [];
    return {
        handlers: handlers, callbacks: callbacks, removedCallbacks: removedCallbacks,
        engine: {
            on: function (name, fn) { handlers.push({ name: name, fn: fn }); },
            off: function (name, fn) {
                var i;
                for (i = 0; i < handlers.length; i++) { if (handlers[i].fn === fn) { handlers.splice(i, 1); return; } }
            }
        },
        viewEnv: {
            addDataChangedCallback: function (kind, id) { callbacks.push([kind, id]); return 42; },
            removeDataChangedCallback: function (cb, id) { removedCallbacks.push([cb, id]); }
        },
        subViews: { ids: function () { return model ? [resId] : []; }, get: function () { return model ? { model: model } : undefined; } },
        model: model
    };
}

// subview mode: the model is found by the string property `component`.
var sent = [];
var model = { component: 'driftkings_sessionstats', payload: '{}', ack: '', onReady: function () { sent.push('onReady'); },
              onRequest: function (arg) { sent.push(['onRequest', arg]); } };
var env = fakeEnvironment(model, 7);
var source = sandbox.DGI.engineModel.createModelSource(env, { mode: 'subview', marker: 'driftkings_sessionstats' });
assert.strictEqual(source.find().resId, 7);
var seen = [];
source.watch(function (snap) { seen.push(snap); });
assert.strictEqual(seen[0].present, true);
assert.deepStrictEqual(env.callbacks, [['model', 7]]);
assert.strictEqual(source.command('onReady'), true);
assert.strictEqual(source.command('onRequest', { request: '{}' }), true);
assert.strictEqual(source.command('missing'), false);
assert.deepStrictEqual(sent, ['onReady', ['onRequest', { request: '{}' }]]);
var changed = env.handlers.filter(function (h) { return h.name === 'viewEnv.onDataChanged'; })[0];
model.payload = '{"v":1}';
changed.fn({}, [], [42]);
assert.strictEqual(seen[seen.length - 1].payload, '{"v":1}');
source.dispose();
assert.strictEqual(env.handlers.length, 0, 'every engine handler must be removed on dispose');
assert.deepStrictEqual(env.removedCallbacks, [[42, 7]]);
assert.strictEqual(source.command('onReady'), false, 'no command after dispose');

// another component's model is never adopted
var other = fakeEnvironment({ component: 'someone_else' }, 3);
var foreign = sandbox.DGI.engineModel.createModelSource(other, { mode: 'subview', marker: 'driftkings_sessionstats' });
assert.strictEqual(foreign.find(), null);
foreign.dispose();

// missing engine capabilities fail with a coded error instead of a TypeError
assert.throws(function () { sandbox.DGI.engineModel.createModelSource({}, { mode: 'subview', marker: 'x' }); },
              function (e) { return e.code === 'missing_capability'; });
console.log('bundle: OK');
