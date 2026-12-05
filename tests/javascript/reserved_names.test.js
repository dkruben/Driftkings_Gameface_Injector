'use strict';
// C1 regression: component names and asset URLs that are inherited Object members must behave like any other name.
var assert = require('assert');
var runtime = require('../../src/gameface/core/runtime.js');
var loader = require('../../src/gameface/core/loader.js');
var lifecycle = require('../../src/gameface/core/lifecycle.js');
var keymap = require('../../src/gameface/core/keymap.js');

var NAMES = ['constructor', 'prototype', '__proto__', 'toString', 'hasOwnProperty', 'valueOf', 'isPrototypeOf', '__defineGetter__'];

function deferredHost() {
    var pending = [], removed = [], cancelled = [];
    function make(url, done, fail) {
        var handle = { remove: function () { removed.push(url); }, cancel: function () { cancelled.push(url); } };
        pending.push({ url: url, done: done, fail: fail });
        return handle;
    }
    return { loadStyle: make, loadScript: make, pending: pending, removed: removed, cancelled: cancelled };
}

NAMES.forEach(function (name) {
    // keymap
    var map = keymap.createKeyMap();
    assert.strictEqual(map.has(name), false, name);
    assert.strictEqual(map.get(name), undefined, name);
    map.set(name, 1);
    assert.strictEqual(map.get(name), 1);
    assert.deepStrictEqual(map.keys(), [name]);
    map.remove(name);
    assert.strictEqual(map.has(name), false);
    assert.strictEqual(Object.prototype.polluted, undefined);

    // runtime: start, ownership claim, duplicate, stop, restart
    var host = deferredHost();
    var rt = runtime.createRuntime(host);
    assert.strictEqual(rt.state(name), undefined, name + ' must be unknown before start');
    var done = [];
    assert.strictEqual(rt.start(name, { scripts: ['coui://mods/dgi/' + name + '.js'] }, function (i) { done.push(i.status); }).status, 'started');
    assert.strictEqual(rt.state(name), 'loading');
    assert.strictEqual(rt.start(name, { scripts: ['coui://mods/dgi/other.js'] }).status, 'duplicate');
    host.pending[0].done();
    assert.deepStrictEqual(done, ['ready']);
    var disposed = 0;
    assert.strictEqual(rt.claim(name, { dispose: function () { disposed++; } }).ok, true);
    assert.strictEqual(rt.claim(name, { dispose: function () {} }).ok, false);
    assert.strictEqual(rt.stop(name).disposed, true);
    assert.strictEqual(disposed, 1);
    assert.strictEqual(rt.state(name), 'disposed');
    assert.strictEqual(rt.stop(name).disposed, true);
    assert.strictEqual(disposed, 1, 'double stop must not dispose twice');
    assert.strictEqual(rt.start(name, { scripts: ['coui://mods/dgi/again.js'] }).status, 'started');
    host.pending[host.pending.length - 1].done();
    assert.strictEqual(rt.state(name), 'ready');
    var all = rt.dispose();
    assert.deepStrictEqual(Object.keys(all), [name]);
    assert.strictEqual(all[name].disposed, true);

    // runtime: cancellation while loading, late completion ignored, late claim refused
    host = deferredHost();
    rt = runtime.createRuntime(host);
    rt.start(name, { scripts: ['coui://mods/dgi/slow.js'] }, function () { assert.fail('onDone after stop'); });
    assert.strictEqual(rt.stop(name).disposed, true);
    assert.deepStrictEqual(host.cancelled, ['coui://mods/dgi/slow.js']);
    host.pending[0].done();                       // late completion
    var late = 0;
    assert.strictEqual(rt.claim(name, { dispose: function () { late++; } }).ok, false);
    assert.strictEqual(late, 1, 'a late owner must be disposed at once');
    assert.strictEqual(host.removed.length >= 1, true);

    // loader: URLs named like Object members are owned, rejected when duplicated and released on dispose
    host = deferredHost();
    var ld = loader.createLoader(host);
    assert.strictEqual(ld.ownerOf(name), undefined);
    assert.strictEqual(ld.load('a', { scripts: [name] }).status, 'started');
    assert.strictEqual(ld.ownerOf(name), 'a');
    assert.strictEqual(ld.load('b', { scripts: [name] }).status, 'rejected');
    assert.strictEqual(ld.load('c', { scripts: [name, name] }).status, 'rejected');
    assert.strictEqual(ld.dispose('a').disposed, true);
    assert.strictEqual(ld.ownerOf(name), undefined);

    // lifecycle: owner registry
    var owners = lifecycle.createOwnerRegistry();
    assert.strictEqual(owners.state(name), undefined);
    var count = 0;
    assert.strictEqual(owners.claim(name, { dispose: function () { count++; } }).ok, true);
    assert.strictEqual(owners.state(name), 'active');
    assert.strictEqual(owners.claim(name, {}).reason, 'duplicate');
    assert.strictEqual(owners.guard(name, function () { return 7; })(), 7);
    assert.strictEqual(owners.dispose(name).disposed, true);
    assert.strictEqual(owners.guard(name, function () { return 7; })(), undefined);
    assert.strictEqual(count, 1);
    owners.retire('x' + name);
    assert.strictEqual(owners.state('x' + name), 'retired');
});

// disposeAll must report every name exactly once.
var many = lifecycle.createOwnerRegistry();
NAMES.forEach(function (n) { many.claim(n, {}); });
assert.deepStrictEqual(Object.keys(many.disposeAll()).sort(), NAMES.slice().sort());
assert.strictEqual({}.polluted, undefined);
console.log('reserved_names: OK (' + NAMES.length + ' names)');
