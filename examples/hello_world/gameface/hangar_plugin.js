/*
 * Driftkings System Monitor - hangar plugin module (ES module, as required by the native
 * `loadPlugin(url)` contract: `await import(url)`, `default.plugin` must be a function,
 * `plugin({id,url})` returns an object with init/destroy; `init` result is rendered).
 *
 * This file only bootstraps: it loads the DGI runtime bundle and the entry script with
 * plain <script> tags (the runtime that normally loads assets does not exist yet), then
 * starts the System Monitor 'hangar' component. destroy() stops it and removes the tags it created.
 */
var BASE = 'coui://gui/gameface/mods/dgi/';
var created = [];

function loadScript(url) {
    return new Promise(function (resolve, reject) {
        var node = document.createElement('script');
        node.async = false;
        node.src = url;
        node.onload = function () { resolve(); };
        node.onerror = function () { reject(new Error('DGI bootstrap cannot load ' + url)); };
        created.push(node);
        document.head.appendChild(node);
    });
}

function cleanup() {
    while (created.length) {
        var node = created.pop();
        node.onload = null;
        node.onerror = null;
        if (node.parentNode) { node.parentNode.removeChild(node); }
    }
}

function EmptyComponent() { return null; }

export default {
    plugin: async function () {
        return {
            init: async function () {
                if (!window.DGI) { await loadScript(BASE + 'dgi_runtime.js'); }
                if (!window.DGI_SYSMON_ENTRY) { await loadScript(BASE + 'hello_world/monitor_entry.js'); }
                var result = window.DGI_SYSMON_ENTRY.start('hangar');
                if (result.status !== 'started' && result.status !== 'duplicate') {
                    console.error('[DGI monitor] hangar start failed', result);
                }
                return EmptyComponent;
            },
            destroy: async function () {
                if (window.DGI_SYSMON_ENTRY) { window.DGI_SYSMON_ENTRY.stop('hangar'); }
                cleanup();
            }
        };
    }
};
