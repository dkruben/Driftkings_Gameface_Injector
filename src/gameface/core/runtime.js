/*
 * DGI runtime - composes loader.js and lifecycle.js behind one explicit `host`.
 *
 * ES5. Engine independent: it never touches `window`, `engine`,
 * `window.subViews` or the DOM itself. A host adapter (to be written and
 * validated separately) supplies loadStyle/loadScript and, optionally,
 * addListener/removeListener/log. Not validated in a real Gameface runtime.
 *
 * Component states: 'loading' -> 'ready' | 'failed' | 'cancelled' -> 'disposed'.
 */
(function (root, factory) {
    'use strict';
    if (typeof module === 'object' && module && module.exports) {
        module.exports = factory(require('./loader.js'), require('./lifecycle.js'));
    } else {
        root.DGI = root.DGI || {};
        root.DGI.runtime = factory(root.DGI.loader, root.DGI.lifecycle);
    }
}(typeof self !== 'undefined' ? self : this, function (loaderLib, lifecycleLib) {
    'use strict';

    var MAX_ERRORS = 100;

    function createRuntime(host) {
        var missing = loaderLib.missingCapabilities(host);
        if (missing.length) {
            throw loaderLib.DgiError('missing_capability', 'host lacks: ' + missing.join(', '));
        }
        var loader = loaderLib.createLoader(host);
        var owners = lifecycleLib.createOwnerRegistry(host);
        var errors = [];
        var states = {};          // name -> state
        var disposedRuntime = false;

        function report(code, name, error) {
            var item = { code: code, name: name, message: String(error && error.message || error) };
            errors.push(item);
            if (errors.length > MAX_ERRORS) { errors.shift(); }
            if (host && typeof host.log === 'function') {
                try { host.log('error', item); } catch (e) { /* logging must never throw */ }
            }
            return item;
        }

        /**
         * start(name, spec, onDone) -> { status: 'started' | 'duplicate' | 'rejected' | 'disposed', error? }
         * spec = { styles: [url], scripts: [url] }. onDone({name,status,error}) fires once.
         */
        function start(name, spec, onDone) {
            if (disposedRuntime) { return { status: 'disposed' }; }
            if (states[name] === 'loading' || states[name] === 'ready') { return { status: 'duplicate' }; }
            if (states[name] === 'failed' || states[name] === 'cancelled' || states[name] === 'disposed') {
                owners.release(name);
            }
            var previousState = states[name];
            states[name] = 'loading';
            var result = loader.load(name, spec, function (info) {
                if (disposedRuntime || states[name] !== 'loading') { return; }
                states[name] = info.status === 'loaded' ? 'ready' : info.status;
                if (info.status === 'failed') { report(info.error && info.error.code || 'load_failed', name, info.error); }
                if (typeof onDone === 'function') {
                    try { onDone({ name: name, status: states[name], error: info.error }); } catch (e) { report('callback_error', name, e); }
                }
            });
            if (result.status !== 'started') {
                if (previousState === undefined) { delete states[name]; }
                else { states[name] = previousState; }
            }
            if (result.status === 'rejected') { report(result.error && result.error.code || 'rejected', name, result.error); }
            return result;
        }

        /**
         * claim(name, owner): called by a loaded script to hand over its owner object.
         * Refused (and the owner disposed at once) when the component was cancelled or
         * disposed while the script was still in flight.
         */
        function claim(name, owner) {
            if (disposedRuntime || states[name] === 'cancelled' || states[name] === 'disposed' || states[name] === undefined) {
                if (owner && typeof owner.dispose === 'function') {
                    try { owner.dispose(); } catch (e) { report('dispose_error', name, e); }
                }
                return { ok: false, reason: states[name] === undefined ? 'unknown_component' : 'retired' };
            }
            return owners.claim(name, owner);
        }

        /** stop(name): cancel any pending load and dispose assets + owner. Idempotent. */
        function stop(name) {
            if (states[name] === undefined || states[name] === 'disposed') { return { disposed: true, errors: [] }; }
            var wasLoading = states[name] === 'loading';
            if (wasLoading) { loader.cancel(name); }
            // A script that is still executing may claim() after this point; keep it refused.
            owners.retire(name);
            var ownerResult = owners.dispose(name);
            var loaderResult = loader.dispose(name);
            states[name] = 'disposed';
            var all = ownerResult.errors.concat(loaderResult.errors.map(function (e) {
                return { label: 'loader', error: String(e && e.message || e) };
            }));
            if (all.length) { report('cleanup_failed', name, all[0].error); }
            return { disposed: all.length === 0, errors: all };
        }

        function dispose() {
            if (disposedRuntime) { return {}; }
            var out = {}, k;
            for (k in states) { if (states.hasOwnProperty(k)) { out[k] = stop(k); } }
            disposedRuntime = true;
            return out;
        }

        return {
            start: start, claim: claim, stop: stop, dispose: dispose,
            state: function (name) { return states[name]; },
            errors: function () { return errors.slice(); },
            owners: owners,
            loader: loader
        };
    }

    return { createRuntime: createRuntime };
}));
