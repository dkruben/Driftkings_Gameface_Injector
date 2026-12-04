'use strict';
var assert = require('assert');
var vm = require('vm');
var fs = require('fs');
var path = require('path');
var sandbox = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../examples/hello_world/gameface/monitor.js'), 'utf8'), sandbox);

function Element() {
    this.children = [];
    this.style = {};
}
Element.prototype.appendChild = function (node) { this.children.push(node); node.parentNode = this; };
Element.prototype.removeChild = function (node) { this.children.splice(this.children.indexOf(node), 1); };
Element.prototype.addEventListener = function (type, handler) { this[type] = handler; };
Element.prototype.removeEventListener = function (type, handler) {
    assert.strictEqual(this[type], handler);
    delete this[type];
};
var body = new Element(), button, watch, sent = [], logs = [];
var snap = {
    present: true,
    payload: JSON.stringify({ v: 1, seq: 1, type: 'monitor', data: {
        version: 1, component: sandbox.DGI_SYSMON.COMPONENT, context: 'hangar'
    }}),
    ack: JSON.stringify({ v: 1, ack: 'onReady', context: 'hangar',
        component: sandbox.DGI_SYSMON.COMPONENT, instance_id: 'hangar#2' })
};
var view = sandbox.DGI_SYSMON.create({
    document: { body: body, createElement: function (tag) {
        var node = new Element();
        if (tag === 'button') { button = node; }
        return node;
    }},
    owners: { guard: function (name, handler) { return handler; } },
    log: function (level, data) { logs.push(data); },
    source: {
        watch: function (handler) { watch = handler; },
        read: function () { return snap; },
        command: function (name, arg) { sent.push([name, arg]); return true; }
    }
});
assert.strictEqual(button.disabled, true);
assert.strictEqual(button.className, 'dgi-sm-ping');
var css = fs.readFileSync(path.join(__dirname, '../../examples/hello_world/gameface/monitor.css'), 'utf8');
assert(/\.dgi-sm-panel\s*\{[^}]*pointer-events:\s*none/.test(css));
assert(/\.dgi-sm-ping\s*\{[^}]*pointer-events:\s*auto/.test(css));
watch(snap);
assert.strictEqual(sent[0][0], 'onReady');
assert.strictEqual(button.disabled, false);
button.click();
assert.strictEqual(logs[0].code, 'monitor_ping_click');
assert.strictEqual(logs[0].instance_id, 'hangar#2');
assert.strictEqual(logs[0].disabled, false);
assert.strictEqual(body.children[0].children[6].children[1].textContent, 'WAITING');
assert.strictEqual(sent[1][0], 'onRequest');
assert.deepStrictEqual(Object.keys(sent[1][1]), ['request']);
var request = JSON.parse(sent[1][1].request);
assert.strictEqual(request.operation, 'ping');
assert.strictEqual(request.instance_id, 'hangar#2');
function reply(instance, id) {
    watch({ present: true, payload: JSON.stringify({
        v: 1, seq: 2, type: 'hangar.response', data: { request_id: id,
            instance_id: instance, ok: true, value: { message: 'Python Pong' } }
    }) });
}
reply('hangar#1', request.request_id);
reply('hangar#2', 'old-id');
assert.strictEqual(button.disabled, true);
reply('hangar#2', request.request_id);
assert.strictEqual(button.disabled, false);
assert.strictEqual(body.children[0].children[6].children[1].textContent, 'Python Pong');
button.click();
var second = JSON.parse(sent[2][1].request);
assert.notStrictEqual(second.request_id, request.request_id);
reply('hangar#2', request.request_id);
assert.strictEqual(button.disabled, true);
reply('hangar#2', second.request_id);
assert.strictEqual(button.disabled, false);
view.dispose();
assert.strictEqual(button.click, undefined);
assert.strictEqual(body.children.length, 0);
reply('hangar#2', request.request_id);
