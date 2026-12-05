# -*- coding: utf-8 -*-
"""Canonical DGI test entry point (works from a clean checkout; no game client needed).

    python tests/run_tests.py            # STRICT (default, for CI and release validation)
    python tests/run_tests.py --local    # development: a missing optional environment is SKIPPED, clearly reported

Steps: Python 3 unit tests, Python 2.7 unit tests, every ``*.test.js`` under ``tests/`` with Node, and the build
verification (framework build with Python 2.7, manifest verification, deterministic rebuild comparison, independence
from examples/, and the two example packages built twice and compared).

STRICT mode fails when: Python 2.7 is missing or is not 2.7.x, Node is missing or finds no test, any test is skipped,
or the build verification cannot run. Nothing is installed or downloaded. Locate the interpreters with ``--py2`` /
``--node`` or the environment variables ``DGI_PY2`` / ``DGI_NODE``; default Python 2.7 is ``F:\\Python27\\python.exe``,
default Node is ``node`` on the PATH. ``--inner`` runs only the current interpreter's unittest suites (internal).
Exit code 0 only when every required step succeeded.
"""
from __future__ import print_function

import argparse
import os
import subprocess
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SUITES = ((os.path.join(HERE, 'public'), 'test_*.py'), (os.path.join(HERE, 'python'), 'test_hangar_requests.py'))
DEFAULT_PY2 = r'F:\Python27\python.exe'


def run_inner():
    sys.path.insert(0, os.path.join(ROOT, 'src', 'python'))
    total = failed = errors = skipped = 0
    for start, pattern in SUITES:
        sys.path.insert(0, start)
        suite = unittest.defaultTestLoader.discover(start, pattern=pattern, top_level_dir=start)
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        total += result.testsRun
        failed += len(result.failures)
        errors += len(result.errors)
        skipped += len(result.skipped)
    print('SUMMARY python %d.%d: run=%d failed=%d errors=%d skipped=%d' % (
        sys.version_info[0], sys.version_info[1], total, failed, errors, skipped))
    return 0 if not (failed or errors or skipped or total == 0) else 1


def run_child(label, command):
    print('== %s' % label)
    sys.stdout.flush()
    try:
        return subprocess.call(command, cwd=ROOT)
    except OSError as exc:
        print('cannot start %s: %s' % (command[0], exc))
        return 127


def capture(command):
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, _ = proc.communicate()
        return out.decode('utf-8', 'replace').strip()
    except OSError:
        return None


def node_tests():
    for folder, _dirs, names in os.walk(HERE):
        for name in sorted(names):
            if name.endswith('.test.js'):
                yield os.path.join(folder, name)


def build_step(py2):
    """Framework build + manifest verification + deterministic rebuild + independence from ``examples/``;
    then the example packages (built twice, compared)."""
    sys.path.insert(0, os.path.join(ROOT, 'build_tools'))
    import package_manifest
    import build
    import build_examples
    scratch = tempfile.mkdtemp(prefix='dgi_build_check_')
    try:
        framework_dir = os.path.join(scratch, 'framework')
        build.build(framework_dir, py2)
        result = package_manifest.verify_build_dir(framework_dir, rebuild=True, py2=py2)
        # Independence: a tree holding ONLY src/ and build_tools/ (no examples, tests or docs) builds the same package.
        bare = os.path.join(scratch, 'bare')
        for folder in ('src', 'build_tools'):
            shutil.copytree(os.path.join(ROOT, folder), os.path.join(bare, folder),
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        bare_out = os.path.join(scratch, 'bare_out')
        code = subprocess.call([sys.executable, '-B', os.path.join(bare, 'build_tools', 'build.py'), '--py2', py2, '--out', bare_out],
                               stdout=subprocess.PIPE)
        bare_result = package_manifest.verify_build_dir(bare_out, rebuild=False, py2=py2) if code == 0 else None
        if bare_result is None or bare_result['sha256'] != result['sha256']:
            raise RuntimeError('the framework build depends on content outside src/ and build_tools/')
        first, second = os.path.join(scratch, 'ex1'), os.path.join(scratch, 'ex2')
        one = build_examples.build(first, py2)
        two = build_examples.build(second, py2)
        if one != two:
            raise RuntimeError('example packages are not reproducible')
        names = sorted(one['packages'])
        if len(names) != 2 or any(name == build.PACKAGE_FILE for name in names):
            raise RuntimeError('unexpected example packages: %s' % names)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    print('build verified (deterministic rebuild identical): %(id)s %(version)s sha256=%(sha256)s size=%(size)d entries=%(entries)d' % result)
    print('framework build is independent of examples/; example packages reproducible:')
    for name in names:
        print('  %s sha256=%s size=%d' % (name, one['packages'][name]['sha256'], one['packages'][name]['size']))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--inner', action='store_true')
    parser.add_argument('--local', action='store_true', help='development mode: missing optional environments are SKIPPED')
    parser.add_argument('--py2', default=os.environ.get('DGI_PY2', DEFAULT_PY2))
    parser.add_argument('--node', default=os.environ.get('DGI_NODE', 'node'))
    args = parser.parse_args(argv)
    if args.inner:
        return run_inner()
    strict = not args.local
    results = {}          # label -> 'OK' | 'FAILED' | 'SKIPPED'
    label = 'python %d.%d' % sys.version_info[:2]
    results[label] = 'OK' if run_child('Python %d.%d' % sys.version_info[:2], [sys.executable, '-B', __file__, '--inner']) == 0 else 'FAILED'

    py2_ok = False
    version = capture([args.py2, '--version']) if os.path.isfile(args.py2) else None
    if version is None or not version.startswith('Python 2.7'):
        print('%s Python 2.7: %s' % ('MISSING' if strict else 'SKIPPED', ('%s (%s)' % (args.py2, version)) if version else '%s not found (use --py2 or DGI_PY2)' % args.py2))
        results['python 2.7'] = 'FAILED' if strict else 'SKIPPED'
    else:
        py2_ok = True
        results['python 2.7'] = 'OK' if run_child('%s (%s)' % (version, args.py2), [args.py2, '-E', '-s', '-B', __file__, '--inner']) == 0 else 'FAILED'

    node_version = capture([args.node, '--version'])
    files = list(node_tests())
    if node_version is None:
        print('%s Node: %s not found (use --node or DGI_NODE)' % ('MISSING' if strict else 'SKIPPED', args.node))
        results['node'] = 'FAILED' if strict else 'SKIPPED'
    elif not files:
        print('no *.test.js files found')
        results['node'] = 'FAILED'
    else:
        for path in files:
            name = 'node ' + os.path.relpath(path, ROOT).replace('\\', '/')
            results[name] = 'OK' if run_child('%s (%s)' % (name, node_version), [args.node, path]) == 0 else 'FAILED'

    if py2_ok:
        print('== framework and example build verification')
        sys.stdout.flush()
        try:
            build_step(args.py2)
            results['build'] = 'OK'
        except Exception as exc:
            print('BUILD VERIFICATION FAILED: %s: %s' % (type(exc).__name__, exc))
            results['build'] = 'FAILED'
    else:
        results['build'] = 'FAILED' if strict else 'SKIPPED'
        print('%s framework build verification (needs Python 2.7)' % ('MISSING' if strict else 'SKIPPED'))

    print('== RESULT (%s mode)' % ('STRICT' if strict else 'LOCAL'))
    for key in sorted(results):
        print('%-48s %s' % (key, results[key]))
    skipped = [k for k in results if results[k] == 'SKIPPED']
    if skipped:
        print('NOTE: %d required step(s) were SKIPPED in local mode; this is NOT a full validation.' % len(skipped))
    return 0 if all(v in ('OK', 'SKIPPED') for v in results.values()) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
