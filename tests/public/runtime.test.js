'use strict';

var assert = require('assert');
var runtime = require('../../src/gameface/core/runtime.js');

function loadImmediately(url, done) {
    done();
    return { remove: function () {} };
}

var instance = runtime.createRuntime({
    loadStyle: loadImmediately,
    loadScript: loadImmediately
});

function checkStart(name, spec) {
    var statuses = [];
    var result = instance.start(name, spec, function (info) {
        statuses.push(info.status);
    });
    assert.strictEqual(result.status, 'started');
    assert.strictEqual(instance.state(name), 'ready');
    assert.deepStrictEqual(statuses, ['ready']);
    assert.strictEqual(instance.stop(name).disposed, true);
}

checkStart('empty', {});
checkStart('synchronous', { scripts: ['coui://mods/dgi/runtime.js'] });
