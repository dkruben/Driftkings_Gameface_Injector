/*
 * DGI Hangar Example - plugin module (an ES module: the client's user-missions widget runs
 * `await import(url)` and then calls `default.plugin()`).
 *
 * Steps shown here:
 *   1. load the DGI runtime bundle once (it defines window.DGI);
 *   2. create a DGI runtime that loads this example's CSS and JS and OWNS them;
 *   3. when the assets are ready, claim ownership and create the component;
 *   4. destroy() stops the runtime, which removes the tags, the handlers and the component.
 */
var DGI_BUNDLE = 'coui://gui/gameface/mods/dgi/dgi_runtime.js';
var BASE = 'coui://gui/gameface/mods/dgi_example_hangar/';
var NAME = 'dgi_example_hangar';

var bundleTag = null;
var active = null;

function loadBundle() {
    return new Promise(function (resolve, reject) {
        if (window.DGI) { resolve(); return; }
        bundleTag = document.createElement('script');
        bundleTag.src = DGI_BUNDLE;
        bundleTag.onload = function () { resolve(); };
        bundleTag.onerror = function () { reject(new Error('DGI runtime bundle is not installed')); };
        document.head.appendChild(bundleTag);
    });
}

function start() {
    var DGI = window.DGI;
    var host = DGI.domHost.createDomHost(document, { console: window.console });
    var rt = DGI.runtime.createRuntime(host);
    // 'subview': the Python model is a child view of the hangar document; `marker` is its `component` value.
    var source = DGI.engineModel.createModelSource(window, { mode: 'subview', marker: 'DgiExampleHangar' });
    var state = { rt: rt, source: source, inner: null };
    var started = rt.start(NAME, { styles: [BASE + 'example.css'], scripts: [BASE + 'example.js'] }, function (info) {
        if (info.status !== 'ready') { return; }
        var owner = { dispose: function () { if (state.inner) { state.inner.dispose(); state.inner = null; } } };
        if (!rt.claim(NAME, owner).ok) { return; }
        state.inner = window.DGI_EXAMPLE_HANGAR.create({
            document: document, source: source,
            guard: function (fn) { return rt.owners.guard(NAME, fn); }
        });
    });
    if (started.status !== 'started') { source.dispose(); rt.dispose(); return null; }
    return state;
}

function stop() {
    if (active) {
        active.rt.stop(NAME);
        active.source.dispose();
        active.rt.dispose();
        active = null;
    }
    if (bundleTag && bundleTag.parentNode) { bundleTag.parentNode.removeChild(bundleTag); }
    bundleTag = null;
}

export default {
    plugin: async function () {
        return {
            init: async function () {
                await loadBundle();
                if (!active) { active = start(); }
                return function EmptyComponent() { return null; };
            },
            destroy: async function () { stop(); }
        };
    }
};
