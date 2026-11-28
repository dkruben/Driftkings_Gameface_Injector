/*
 * DGI engine model adapter - reads the Python-published ViewModel and sends
 * commands back, through the Gameface globals observed in the CT #996 hangar
 * bundle (`window.subViews.{ids,get}`, `engine.on/off`, events `subViews.onAdded`,
 * `subViews.onRemoved`, `viewEnv.onDataChanged`, `viewEnv.addDataChangedCallback`,
 * `viewEnv.removeDataChangedCallback`, root `window.model`). ES5.
 *
 * Capabilities are probed, never assumed. Two modes:
 *   'subview' - the model is a child view of the document (hangar plugin route)
 *   'root'    - the model is the document's own root model (owned window route)
 * The model is recognised by its string property `component` === marker.
 * Commands are plain functions on the model object (`model.onReady()`), as the
 * native bundle's `createCallback` calls them. Behaviour inside a real client is
 * NOT validated yet (Phase 2B).
 */
(function (root, factory) {
    'use strict';
    if (typeof module === 'object' && module && module.exports) {
        module.exports = factory();
    } else {
        root.DGI = root.DGI || {};
        root.DGI.engineModel = factory();
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    function missingCapabilities(env, mode) {
        var m = [];
        if (!env) { return ['environment']; }
        if (!env.engine || typeof env.engine.on !== 'function' || typeof env.engine.off !== 'function') { m.push('engine.on/off'); }
        if (!env.viewEnv || typeof env.viewEnv.addDataChangedCallback !== 'function' ||
            typeof env.viewEnv.removeDataChangedCallback !== 'function') { m.push('viewEnv.addDataChangedCallback/removeDataChangedCallback'); }
        if (mode === 'subview') {
            if (!env.subViews || typeof env.subViews.ids !== 'function' || typeof env.subViews.get !== 'function') { m.push('subViews.ids/get'); }
        } else if (mode === 'root') {
            if (env.model === undefined) { m.push('model'); }
        } else {
            m.push('mode');
        }
        return m;
    }

    /**
     * createModelSource(env, {mode, marker}) -> { find, read, watch, command, dispose }
     * watch(listener) -> listener({ present, resId, payload, ack }) on every relevant change
     */
    function createModelSource(env, options) {
        options = options || {};
        var mode = options.mode, marker = options.marker;
        var missing = missingCapabilities(env, mode);
        if (missing.length || typeof marker !== 'string' || !marker) {
            var e = new Error('model source unavailable: ' + (missing.length ? missing.join(', ') : 'marker'));
            e.name = 'DgiError';
            e.code = 'missing_capability';
            throw e;
        }
        var disposed = false, listener = null;
        var watched = { resId: null, callbackId: null };
        var engineHandlers = [];

        function isMine(model) { return !!model && model.component === marker; }

        function find() {
            if (mode === 'root') { return isMine(env.model) ? { resId: 0, model: env.model } : null; }
            var ids = env.subViews.ids(), i, view;
            for (i = 0; i < ids.length; i++) {
                view = env.subViews.get(ids[i]);
                if (view && isMine(view.model)) { return { resId: ids[i], model: view.model }; }
            }
            return null;
        }

        function snapshot() {
            var found = find();
            if (!found) { return { present: false, resId: null, payload: null, ack: null }; }
            return { present: true, resId: found.resId, payload: found.model.payload, ack: found.model.ack };
        }

        function notify() {
            if (disposed || !listener) { return; }
            try { listener(snapshot()); } catch (err) { /* a throwing listener must not break the engine callback */ }
        }

        function unwatchModel() {
            if (watched.callbackId !== null) {
                try { env.viewEnv.removeDataChangedCallback(watched.callbackId, watched.resId); } catch (err) { /* best effort */ }
            }
            watched.callbackId = null;
            watched.resId = null;
        }

        function watchModel() {
            var found = find();
            if (!found) { unwatchModel(); return; }
            if (watched.callbackId !== null && watched.resId === found.resId) { return; }
            unwatchModel();
            watched.resId = found.resId;
            watched.callbackId = env.viewEnv.addDataChangedCallback('model', found.resId, true);
        }

        function on(name, fn) {
            env.engine.on(name, fn);
            engineHandlers.push({ name: name, fn: fn });
        }

        function watch(fn) {
            if (disposed) { throw new Error('model source disposed'); }
            if (listener) { throw new Error('model source already watched'); }
            listener = fn;
            on('viewEnv.onDataChanged', function (data, indexes, callbackIDs) {
                if (disposed) { return; }
                if (callbackIDs && watched.callbackId !== null && callbackIDs.indexOf(watched.callbackId) >= 0) { notify(); }
            });
            if (mode === 'subview') {
                on('subViews.onAdded', function () { if (!disposed) { watchModel(); notify(); } });
                on('subViews.onRemoved', function () { if (!disposed) { watchModel(); notify(); } });
            }
            watchModel();
            notify();
        }

        /** command(name, arg) -> true if the model exposes the function and it ran without throwing */
        function command(name, arg) {
            if (disposed) { return false; }
            var found = find();
            if (!found || typeof found.model[name] !== 'function') { return false; }
            try {
                if (arg === undefined) { found.model[name](); } else { found.model[name](arg); }
                return true;
            } catch (err) { return false; }
        }

        function dispose() {
            if (disposed) { return; }
            disposed = true;
            unwatchModel();
            while (engineHandlers.length) {
                var h = engineHandlers.pop();
                try { env.engine.off(h.name, h.fn); } catch (err) { /* best effort */ }
            }
            listener = null;
        }

        return { find: find, read: snapshot, watch: watch, command: command, dispose: dispose };
    }

    return { createModelSource: createModelSource, missingCapabilities: missingCapabilities };
}));
