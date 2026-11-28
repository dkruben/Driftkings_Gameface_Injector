/*
 * DGI DOM host adapter - implements the `host` contract of core/loader.js on top
 * of a document-like object. ES5. It touches ONLY: createElement, appendChild /
 * removeChild on `doc.head` (falling back to `doc.body`), and the properties
 * href/rel/src/async/onload/onerror on the created elements; plus
 * addEventListener/removeEventListener on listener targets. Every required
 * capability is probed explicitly; nothing is assumed. Not validated in a real
 * Gameface runtime yet (Phase 2B).
 */
(function (root, factory)
{
    'use strict';
    if (typeof module === 'object' && module && module.exports)
    {
        module.exports = factory();
    }
    else
    {
        root.DGI = root.DGI || {};
        root.DGI.domHost = factory();
    }
}
(typeof self !== 'undefined' ? self : this, function ()
{
    'use strict';
    function container(doc)
    {
        return (doc && (doc.head || doc.body)) || null;
    }
    /** Names of the missing capabilities (empty array when usable). */
    function missingCapabilities(doc)
    {
        var missing = [], c = container(doc);
        if (!doc || typeof doc.createElement !== 'function')
        {
            missing.push('document.createElement');
        }
        if (!c || typeof c.appendChild !== 'function')
        {
            missing.push('head/body.appendChild');
        }
        if (!c || typeof c.removeChild !== 'function')
        {
            missing.push('head/body.removeChild');
        }
        return missing;
    }

    function createDomHost(doc, options)
    {
        var missing = missingCapabilities(doc);
        if (missing.length)
        {
            var e = new Error('dom host lacks: ' + missing.join(', '));
            e.name = 'DgiError';
            e.code = 'missing_capability';
            throw e;
        }
        var parent = container(doc);
        var logger = options && options.console !== undefined ? options.console : (typeof console !== 'undefined' ? console : null);

        function makeHandle(node)
        {
            var removed = false;
            return {
                node: node,
                remove: function ()
                {
                    if (removed)
                    {
                        return;
                    }
                    removed = true;
                    node.onload = null;
                    node.onerror = null;
                    if (node.parentNode && typeof node.parentNode.removeChild === 'function')
                    {
                        node.parentNode.removeChild(node);
                    }
                    else if (parent && typeof parent.removeChild === 'function')
                    {
                        parent.removeChild(node);
                    }
                },
                cancel: function () {
                    node.onload = null;
                    node.onerror = null;
                }
            };
        }

        function load(tag, setup, url, ok, err) {
            var node = doc.createElement(tag);
            setup(node, url);
            node.onload = function () { ok(); };
            node.onerror = function () { err('request failed'); };
            parent.appendChild(node);
            return makeHandle(node);
        }

        return{
            loadStyle: function (url, ok, err)
            {
                return load('link', function (n, u) { n.rel = 'stylesheet'; n.href = u; }, url, ok, err);
            },
            loadScript: function (url, ok, err)
            {
                return load('script', function (n, u) { n.async = false; n.src = u; }, url, ok, err);
            },
            addListener: function (target, type, fn)
            {
                if (!target || typeof target.addEventListener !== 'function') { throw new Error('target cannot listen'); }
                target.addEventListener(type, fn, false);
            },
            removeListener: function (target, type, fn)
            {
                if (target && typeof target.removeEventListener === 'function') { target.removeEventListener(type, fn, false); }
            },
            log: function (level, item)
            {
                if (!logger) { return; }
                var fn = logger[level] || logger.log;
                if (typeof fn === 'function') { fn.call(logger, '[DGI] ' + (item && item.code || ''), item); }
            }
        };
    }

    return {
        createDomHost: createDomHost, missingCapabilities: missingCapabilities
    };
}));
