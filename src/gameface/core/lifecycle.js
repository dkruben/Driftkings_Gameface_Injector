/*
 * DGI owner lifecycle - explicit ownership and idempotent disposal for the
 * JavaScript side of a component. ES5; no DOM / engine access; listener
 * attachment goes through an optional `host` (addListener/removeListener).
 *
 * Owner states: 'active' -> 'disposing' -> 'disposed' | 'failed'.
 * 'disposed' means every registered disposer ran without throwing; it is not
 * proof that the engine released anything.
 */
(function (root, factory) {
    'use strict';
    if (typeof module === 'object' && module && module.exports) {
        module.exports = factory(require('./keymap.js'));
    } else {
        root.DGI = root.DGI || {};
        root.DGI.lifecycle = factory(root.DGI.keymap);
    }
}(typeof self !== 'undefined' ? self : this, function (keymapLib) {
    'use strict';

    function createOwnerRegistry(host) {
        var owners = keymapLib.createKeyMap();   // name -> record

        function record(name) { return owners.get(name); }

        function runDisposers(rec) {
            var errors = [], list = rec.disposers;
            rec.disposers = [];
            while (list.length) {
                var item = list.pop();
                try { item.fn(); } catch (e) {
                    errors.push({ label: item.label, error: String(e && e.message || e) });
                    rec.disposers.unshift(item);   // keep failed disposer for a retry
                }
            }
            return errors;
        }

        /**
         * claim(name, owner) -> { ok, reason? }
         * `owner` may expose dispose(). A name can be claimed once while live.
         * Claiming a name that was already disposed/cancelled by `retire` (late
         * script execution) disposes the owner immediately and returns ok=false.
         */
        function claim(name, owner) {
            var rec = record(name);
            if (rec && rec.state === 'retired') {
                if (owner && typeof owner.dispose === 'function') {
                    try { owner.dispose(); } catch (e) { /* ignore: already retired */ }
                }
                return { ok: false, reason: 'retired' };
            }
            if (rec && (rec.state === 'active' || rec.state === 'disposing')) {
                return { ok: false, reason: 'duplicate' };
            }
            if (rec && rec.state === 'failed') {
                return { ok: false, reason: 'cleanup_failed' };   // dispose() must succeed first
            }
            rec = { state: 'active', owner: owner || null, disposers: [], errors: [] };
            owners.set(name, rec);
            return { ok: true };
        }

        /**
         * retire(name): mark `name` so that any later claim() is refused and
         * disposed at once. Used when loading is cancelled/disposed while a
         * script may still execute afterwards.
         */
        function retire(name) {
            var rec = record(name);
            if (!rec) { owners.set(name, { state: 'retired', owner: null, disposers: [], errors: [] }); return; }
            if (rec.state === 'disposed') { rec.state = 'retired'; }
        }

        /** release(name): forget a retired/disposed record so the name can be claimed again. */
        function release(name) {
            var rec = record(name);
            if (rec && (rec.state === 'retired' || rec.state === 'disposed')) { owners.remove(name); return true; }
            return false;
        }

        function addDisposer(name, fn, label) {
            var rec = record(name);
            if (!rec || rec.state !== 'active' || typeof fn !== 'function') { return false; }
            rec.disposers.push({ fn: fn, label: label || 'disposer' });
            return true;
        }

        /** listen(name, target, type, fn): attach through host and auto-remove on dispose. */
        function listen(name, target, type, fn) {
            if (!host || typeof host.addListener !== 'function' || typeof host.removeListener !== 'function') {
                return { ok: false, reason: 'missing_capability' };
            }
            var rec = record(name);
            if (!rec || rec.state !== 'active') { return { ok: false, reason: 'not_active' }; }
            host.addListener(target, type, fn);
            rec.disposers.push({ label: 'listener:' + type, fn: function () { host.removeListener(target, type, fn); } });
            return { ok: true };
        }

        /** guard(name, fn): wrapper that does nothing once the owner is no longer active. */
        function guard(name, fn) {
            return function () {
                var rec = record(name);
                if (!rec || rec.state !== 'active') { return undefined; }
                return fn.apply(this, arguments);
            };
        }

        /** dispose(name) -> { disposed, errors }. Idempotent; retries failed disposers. */
        function dispose(name) {
            var rec = record(name);
            if (!rec) { return { disposed: true, errors: [] }; }
            if (rec.state === 'disposed' || rec.state === 'retired') { return { disposed: true, errors: [] }; }
            rec.state = 'disposing';
            var errors = runDisposers(rec), ownerError = null;
            if (rec.owner && typeof rec.owner.dispose === 'function') {
                var o = rec.owner;
                rec.owner = null;
                try { o.dispose(); } catch (e) {
                    ownerError = String(e && e.message || e);
                    rec.owner = o;   // keep it so a retry can call dispose() again
                }
            }
            if (ownerError) { errors.push({ label: 'owner.dispose', error: ownerError }); }
            rec.errors = errors;
            rec.state = errors.length ? 'failed' : 'disposed';
            if (errors.length) { rec.state = 'failed'; }
            return { disposed: !errors.length, errors: errors };
        }

        function disposeAll() {
            var out = {}, names = owners.keys(), i;
            for (i = 0; i < names.length; i++) { keymapLib.setOwn(out, names[i], dispose(names[i])); }
            return out;
        }

        return {
            claim: claim, retire: retire, release: release, addDisposer: addDisposer, listen: listen,
            guard: guard, dispose: dispose, disposeAll: disposeAll,
            state: function (name) { var r = owners.get(name); return r ? r.state : undefined; },
            errors: function (name) { var r = owners.get(name); return r ? r.errors.slice() : []; }
        };
    }

    return { createOwnerRegistry: createOwnerRegistry };
}));
