/*
 * DGI key map - a string-keyed map that cannot collide with inherited Object properties.
 *
 * Component names and asset URLs come from consumers. In a plain object, names such as `constructor`, `toString`,
 * `hasOwnProperty` or `__proto__` resolve to inherited members. Every key is therefore stored with a `$` prefix,
 * which is safe in any ES5 engine (no reliance on Object.create(null) or `__proto__` semantics).
 */
(function (root, factory) {
    'use strict';
    if (typeof module === 'object' && module && module.exports) {
        module.exports = factory();
    } else {
        root.DGI = root.DGI || {};
        root.DGI.keymap = factory();
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    var hasOwn = Object.prototype.hasOwnProperty;

    function createKeyMap() {
        var data = {};
        return {
            has: function (key) { return hasOwn.call(data, '$' + key); },
            get: function (key) { return hasOwn.call(data, '$' + key) ? data['$' + key] : undefined; },
            set: function (key, value) { data['$' + key] = value; },
            remove: function (key) { delete data['$' + key]; },
            keys: function () {
                var out = [], k;
                for (k in data) { if (hasOwn.call(data, k)) { out.push(k.substring(1)); } }
                return out;
            }
        };
    }

    /** Define an own, enumerable property even for keys such as `__proto__` (a plain assignment would set the prototype). */
    function setOwn(target, key, value) {
        Object.defineProperty(target, key, { value: value, enumerable: true, writable: true, configurable: true });
        return target;
    }

    return { createKeyMap: createKeyMap, setOwn: setOwn };
}));
