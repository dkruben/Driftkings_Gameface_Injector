# -*- coding: utf-8 -*-
"""Canonical DGI test entry point (works from a clean checkout; no game client needed).

    python tests/run_tests.py            # current interpreter + Python 2.7 (if found) + Node (if found)
    python tests/run_tests.py --inner    # only the current interpreter's unittest suites (used internally)

Python 2.7 is located through the DGI_PY2 environment variable or F:\\Python27\\python.exe, the same default the
build tools use. Python 3 is whichever interpreter runs this file. Node tests are the ``*.test.js`` files under
``tests/``. A missing optional interpreter is reported as SKIPPED, never as a pass. Exit code 0 only when every
runner that was executed succeeded.
"""
from __future__ import print_function

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# (directory, file pattern). tests/python holds only the clean-checkout test below; the legacy poc.14 suites that need the
# lost native_fakes/_helpers modules are local-only and deliberately not discovered here.
SUITES = ((os.path.join(HERE, 'public'), 'test_*.py'), (os.path.join(HERE, 'python'), 'test_hangar_requests.py'))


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
    return 0 if not (failed or errors) else 1


def run_child(label, command):
    print('== %s' % label)
    sys.stdout.flush()
    return subprocess.call(command, cwd=ROOT)


def node_tests():
    for folder, _dirs, names in os.walk(HERE):
        for name in sorted(names):
            if name.endswith('.test.js'):
                yield os.path.join(folder, name)


def main(argv):
    if '--inner' in argv:
        return run_inner()
    codes = {}
    codes['python %d.%d' % sys.version_info[:2]] = run_child('Python %d.%d' % sys.version_info[:2],
                                                              [sys.executable, '-B', __file__, '--inner'])
    py2 = os.environ.get('DGI_PY2', r'F:\Python27\python.exe')
    if os.path.isfile(py2):
        codes['python 2.7'] = run_child('Python 2.7 (%s)' % py2, [py2, '-B', __file__, '--inner'])
    else:
        print('SKIPPED Python 2.7: %s not found (set DGI_PY2)' % py2)
    node = os.environ.get('DGI_NODE', 'node')
    for path in node_tests():
        label = 'node ' + os.path.relpath(path, ROOT).replace('\\', '/')
        try:
            codes[label] = run_child(label, [node, path])
        except OSError:
            print('SKIPPED %s: node not found (set DGI_NODE)' % label)
    print('== RESULT')
    for label in sorted(codes):
        print('%-48s %s' % (label, 'OK' if codes[label] == 0 else 'FAILED'))
    return 0 if all(code == 0 for code in codes.values()) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
