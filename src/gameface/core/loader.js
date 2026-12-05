/*
 * DGI loader - ordered, cancellable, ownership-aware asset loading.
 *
 * ES5, no DOM and no engine access. All environment interaction goes through
 * an explicit `host` object (see REQUIRED_HOST). Nothing here has been
 * validated inside a real Gameface runtime.
 *
 * host.loadStyle(url, onLoad, onError)  -> handle
 * host.loadScript(url, onLoad, onError) -> handle
 *   handle.remove()  detach whatever the host created (must be idempotent)
 *   handle.cancel()  OPTIONAL: abort an in-flight request
 */
(function (root, factory) {
    'use strict';
    if (typeof module === 'object' && module && module.exports) {
        module.exports = factory(require('./keymap.js'));
    } else {
        root.DGI = root.DGI || {};
        root.DGI.loader = factory(root.DGI.keymap);
    }
}(typeof self !== 'undefined' ? self : this, function (keymapLib) {
    'use strict';

    var REQUIRED_HOST = ['loadStyle', 'loadScript'];

    function DgiError(code, message) {
        var e = new Error(message || code);
        e.name = 'DgiError';
        e.code = code;
        return e;
    }

    function missingCapabilities(host) {
        var missing = [], i;
        for (i = 0; i < REQUIRED_HOST.length; i++) {
            if (!host || typeof host[REQUIRED_HOST[i]] !== 'function') { missing.push(REQUIRED_HOST[i]); }
        }
        return missing;
    }

    function isArrayOfStrings(v) {
        if (Object.prototype.toString.call(v) !== '[object Array]') { return false; }
        for (var i = 0; i < v.length; i++) { if (typeof v[i] !== 'string' || !v[i]) { return false; } }
        return true;
    }

    function hasDuplicates(list) {
        var seen = keymapLib.createKeyMap(), i;
        for (i = 0; i < list.length; i++) {
            if (seen.has(list[i])) { return true; }
            seen.set(list[i], true);
        }
        return false;
    }

    /**
     * createLoader(host) -> { load, cancel, dispose, disposeAll, status, ownerOf }
     * Statuses: 'loading' | 'loaded' | 'failed' | 'cancelled' | 'disposed' (or undefined if unknown).
     */
    function createLoader(host) {
        var missing = missingCapabilities(host);
        if (missing.length) {
            throw DgiError('missing_capability', 'host lacks: ' + missing.join(', '));
        }
        var entries = keymapLib.createKeyMap();      // name -> entry (live or terminal, until disposed)
        var urlOwner = keymapLib.createKeyMap();     // url -> component name

        function releaseUrls(entry) {
            var i;
            for (i = 0; i < entry.urls.length; i++) {
                if (urlOwner.get(entry.urls[i]) === entry.name) { urlOwner.remove(entry.urls[i]); }
            }
            entry.urls = [];
        }

        function removeNodes(entry) {
            var errors = [], i;
            for (i = entry.handles.length - 1; i >= 0; i--) {
                try {
                    if (entry.handles[i] && typeof entry.handles[i].remove === 'function') { entry.handles[i].remove(); }
                } catch (e) { errors.push(e); }
            }
            entry.handles = [];
            return errors;
        }

        function finish(entry, status, error) {
            if (entry.finished) { return; }
            entry.finished = true;
            entry.status = status;
            entry.error = error || null;
            var done = entry.onDone;
            entry.onDone = null;
            if (status !== 'loaded') { removeNodes(entry); releaseUrls(entry); }
            if (done) {
                try {
                    done({ name: entry.name, status: status, error: entry.error, loaded: entry.loaded.slice() });
                } catch (e) { /* a throwing callback must not break the loader */ }
            }
        }

        /**
         * load(name, spec, onDone) -> { status: 'started' | 'duplicate' | 'rejected', error? }
         * spec = { styles: [url], scripts: [url] }; styles load first, then scripts, strictly in order.
         */
        function load(name, spec, onDone) {
            if (typeof name !== 'string' || !name) { return { status: 'rejected', error: DgiError('bad_name') }; }
            var styles = (spec && spec.styles) || [], scripts = (spec && spec.scripts) || [];
            if (!isArrayOfStrings(styles) || !isArrayOfStrings(scripts) || hasDuplicates(styles.concat(scripts))) {
                return { status: 'rejected', error: DgiError('bad_spec', 'assets must be unique non-empty strings') };
            }
            var existing = entries.get(name);
            if (existing && existing.status !== 'disposed' && existing.status !== 'cancelled' && existing.status !== 'failed') {
                return { status: 'duplicate' };
            }
            if (existing) { removeNodes(existing); releaseUrls(existing); }
            var queue = [], i;
            for (i = 0; i < styles.length; i++) { queue.push({ kind: 'style', url: styles[i] }); }
            for (i = 0; i < scripts.length; i++) { queue.push({ kind: 'script', url: scripts[i] }); }
            for (i = 0; i < queue.length; i++) {
                if (urlOwner.has(queue[i].url)) {
                    return { status: 'rejected', error: DgiError('url_owned', queue[i].url + ' is owned by ' + urlOwner.get(queue[i].url)) };
                }
            }
            var entry = {
                name: name, status: 'loading', finished: false, cancelled: false, error: null,
                handles: [], urls: [], loaded: [], pending: null, onDone: onDone || null
            };
            entries.set(name, entry);
            for (i = 0; i < queue.length; i++) { urlOwner.set(queue[i].url, name); entry.urls.push(queue[i].url); }

            function next(index) {
                if (entry.cancelled || entry.finished) { return; }
                if (index >= queue.length) { finish(entry, 'loaded'); return; }
                var item = queue[index], settled = false, handle;
                function ok() {
                    if (settled) { return; }
                    settled = true;
                    entry.pending = null;
                    if (entry.cancelled) { return; }      // late completion after cancel/dispose: ignore
                    entry.loaded.push(item.url);
                    next(index + 1);
                }
                function fail(err) {
                    if (settled) { return; }
                    settled = true;
                    entry.pending = null;
                    if (entry.cancelled) { return; }
                    finish(entry, 'failed', DgiError('load_failed', 'cannot load ' + item.url + (err ? ': ' + err : '')));
                }
                try {
                    handle = item.kind === 'style' ? host.loadStyle(item.url, ok, fail) : host.loadScript(item.url, ok, fail);
                } catch (e) {
                    settled = true;
                    finish(entry, 'failed', DgiError('host_error', String(e && e.message || e)));
                    return;
                }
                entry.handles.push(handle);
                if (entry.finished && entry.status !== 'loaded') {
                    // The host completed synchronously and the entry already ended: do not leak this node.
                    removeNodes(entry);
                    return;
                }
                if (!settled) { entry.pending = handle; }
            }
            next(0);
            return { status: 'started' };
        }

        function abort(entry) {
            entry.cancelled = true;
            var pending = entry.pending;
            entry.pending = null;
            if (pending && typeof pending.cancel === 'function') {
                try { pending.cancel(); } catch (e) { /* best effort */ }
            }
        }

        /** cancel(name): stop an in-flight load; nodes created so far are removed. Idempotent. */
        function cancel(name) {
            var entry = entries.get(name);
            if (!entry || entry.status === 'cancelled' || entry.status === 'disposed') { return false; }
            if (entry.status === 'loaded' || entry.status === 'failed') { return false; }
            abort(entry);
            finish(entry, 'cancelled');
            return true;
        }

        /** dispose(name): cancel if needed, remove every node, release URL ownership. Idempotent. */
        function dispose(name) {
            var entry = entries.get(name), errors;
            if (!entry || entry.status === 'disposed') { return { disposed: true, errors: [] }; }
            if (entry.status === 'loading') { abort(entry); }
            entry.finished = true;
            entry.onDone = null;
            errors = removeNodes(entry);
            releaseUrls(entry);
            entry.status = 'disposed';
            return { disposed: errors.length === 0, errors: errors };
        }

        function disposeAll() {
            var out = {}, names = entries.keys(), i;
            for (i = 0; i < names.length; i++) { keymapLib.setOwn(out, names[i], dispose(names[i])); }
            return out;
        }

        return {
            load: load,
            cancel: cancel,
            dispose: dispose,
            disposeAll: disposeAll,
            status: function (name) { var e = entries.get(name); return e ? e.status : undefined; },
            ownerOf: function (url) { return urlOwner.get(url); },
            nodeCount: function (name) { var e = entries.get(name); return e ? e.handles.length : 0; }
        };
    }

    return { createLoader: createLoader, missingCapabilities: missingCapabilities, DgiError: DgiError, REQUIRED_HOST: REQUIRED_HOST };
}));
