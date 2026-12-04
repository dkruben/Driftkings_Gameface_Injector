# -*- coding: utf-8 -*-
"""Verified view of the experimental DGI build manifest (single source of package identity/hashes).

``verify_build_dir`` never regenerates or edits anything: it reads ``manifest.json`` and the
``.wotmod`` files of a build directory, recomputes every hash, and returns the identities only when
manifest and archives agree. Historical manifests (``manifest.<label>.json``) are read, never
changed; they let the audit recognise packages from earlier builds.

Rejected (``ManifestError``): missing/unreadable manifest, anything but exactly two packages, an
archive that is missing or not listed, any unexpected file in the directory, a package whose SHA-256,
size, entry set or per-entry hashes differ from the manifest (stale manifest), duplicate or unsafe
zip entries, a ``meta.xml`` version that differs from the manifest, and - optionally - a manifest that
differs from a fresh deterministic rebuild made in a scratch directory (the scratch build is compared
and discarded; it never replaces anything).
"""
from __future__ import print_function

import hashlib
import io
import json
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))

def _default_build_dir():
    """The newest candidate build (``build/candidate-poc.N`` holding a manifest), else the historical ``build/experimental``."""
    base = os.path.join(ROOT, 'build')
    best = None
    if os.path.isdir(base):
        for name in os.listdir(base):
            match = re.match(r'\Acandidate-poc\.(\d+)\Z', name)
            if match and os.path.isfile(os.path.join(base, name, 'manifest.json')):
                number = int(match.group(1))
                if best is None or number > best[0]:
                    best = (number, os.path.join(base, name))
    return best[1] if best else os.path.join(base, 'experimental')


DEFAULT_BUILD_DIR = _default_build_dir()
RUNTIME_BUNDLE = 'res/gui/gameface/mods/dgi/dgi_runtime.js'
HISTORICAL = re.compile(r'^manifest\.[A-Za-z0-9_.-]+\.json$')


class ManifestError(Exception):
    def __init__(self, problems):
        Exception.__init__(self, '; '.join(problems))
        self.problems = list(problems)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _unsafe(name):
    return (name.startswith('/') or '\\' in name or ':' in name or any(p == '..' for p in name.split('/')))


def _history_files(build_dir):
    """Preserved manifests: ``manifest.<label>.json`` of the build directory, plus (for any other build directory, e.g. the
    diagnostic ``build/probe``) the sibling default build directory and the archived builds under ``build/archive/*``."""
    files = []
    for name in sorted(os.listdir(build_dir)):
        if HISTORICAL.match(name):
            files.append((name, os.path.join(build_dir, name)))
    default = os.path.abspath(DEFAULT_BUILD_DIR)
    if os.path.abspath(build_dir) != default and os.path.isdir(default):
        for name in sorted(os.listdir(default)):
            if HISTORICAL.match(name) or name == 'manifest.json':
                files.append(('build/experimental/' + name, os.path.join(default, name)))
    archive = os.path.join(os.path.dirname(default), 'archive')
    if os.path.isdir(archive):
        for sub in sorted(os.listdir(archive)):
            path = os.path.join(archive, sub, 'manifest.json')
            if os.path.isfile(path):
                files.append(('build/archive/%s/manifest.json' % sub, path))
    return files


def historical_manifests(build_dir):
    """``{sha256: {'manifest': file, 'package': name, 'version': v}}`` from every preserved manifest."""
    result = {}
    for label, path in _history_files(build_dir):
        try:
            with io.open(path, encoding='utf-8') as handle:
                data = json.load(handle)
            for pkg, info in data.get('packages', {}).items():
                result.setdefault(info['sha256'], {'manifest': label, 'package': pkg, 'version': data.get('version')})
        except (ValueError, KeyError, OSError, AttributeError):
            continue                                            # unreadable history is ignored, never edited
    return result


def verify_build_dir(build_dir=None, rebuild_check=False, py2=None):
    """Return the verified description of the build or raise :class:`ManifestError`."""
    build_dir = os.path.abspath(build_dir or DEFAULT_BUILD_DIR)
    problems = []
    manifest_path = os.path.join(build_dir, 'manifest.json')
    if not os.path.isdir(build_dir):
        raise ManifestError(['build directory missing: %s' % build_dir])
    if not os.path.isfile(manifest_path):
        raise ManifestError(['manifest.json missing in %s' % build_dir])
    try:
        with io.open(manifest_path, encoding='utf-8') as handle:
            manifest = json.load(handle)
    except ValueError as exc:
        raise ManifestError(['manifest.json is not valid JSON: %s' % exc])
    packages = manifest.get('packages')
    if not isinstance(packages, dict) or len(packages) != 2:
        raise ManifestError(['manifest must list exactly two packages, found %r' % (sorted(packages) if isinstance(packages, dict) else packages)])
    if manifest.get('release') is not False or manifest.get('experimental') is not True:
        problems.append('manifest is not marked experimental/non-release')
    version = manifest.get('version')
    if not isinstance(version, str) and not hasattr(version, 'upper'):
        problems.append('manifest has no version')

    listing = sorted(os.listdir(build_dir))
    allowed = set(packages) | set(['manifest.json'])
    for name in listing:
        if name in allowed or HISTORICAL.match(name):
            continue
        problems.append('unexpected artifact in the build directory: %s' % name)

    verified, roles = {}, {}
    for name in sorted(packages):
        info = packages[name]
        path = os.path.join(build_dir, name)
        if not name.endswith('.wotmod') or os.sep in name or '/' in name:
            problems.append('invalid package name in manifest: %r' % name)
            continue
        if not os.path.isfile(path):
            problems.append('package listed in the manifest is missing: %s' % name)
            continue
        actual = sha256_file(path)
        if actual != info.get('sha256'):
            problems.append('STALE manifest: %s sha256 %s != manifest %s' % (name, actual, info.get('sha256')))
        if os.path.getsize(path) != info.get('size'):
            problems.append('STALE manifest: %s size differs from the manifest' % name)
        try:
            with zipfile.ZipFile(path, 'r') as archive:
                if archive.testzip() is not None:
                    problems.append('%s: zip integrity failure' % name)
                    continue
                entries = [i.filename for i in archive.infolist()]
                if len(entries) != len(set(entries)):
                    problems.append('%s: duplicate zip entries' % name)
                bad = [e for e in entries if _unsafe(e)]
                if bad:
                    problems.append('%s: unsafe entry paths %s' % (name, bad))
                listed = info.get('files', {})
                if sorted(set(entries)) != sorted(listed):
                    problems.append('STALE manifest: %s entry set differs (missing %s, unexpected %s)' % (
                        name, sorted(set(listed) - set(entries)), sorted(set(entries) - set(listed))))
                file_hashes = {}
                for entry in sorted(set(entries)):
                    digest = hashlib.sha256(archive.read(entry)).hexdigest()
                    file_hashes[entry] = digest
                    if entry in listed and listed[entry].get('sha256') != digest:
                        problems.append('STALE manifest: %s:%s content hash differs' % (name, entry))
                meta = ET.fromstring(archive.read('meta.xml'))
                if meta.findtext('version') != version:
                    problems.append('%s: meta.xml version %r != manifest version %r' % (name, meta.findtext('version'), version))
                package_id = meta.findtext('id')
                roles[name] = 'framework' if RUNTIME_BUNDLE in entries else 'example'
                verified[name] = {'path': path, 'sha256': actual, 'size': os.path.getsize(path), 'files': file_hashes,
                                  'id': package_id, 'role': roles[name]}
        except (zipfile.BadZipfile, KeyError, ET.ParseError) as exc:
            problems.append('%s: unreadable archive (%s: %s)' % (name, type(exc).__name__, exc))
    if sorted(roles.values()) != ['example', 'framework'] and len(roles) == 2:
        problems.append('packages must be exactly one framework and one example, found roles %s' % sorted(roles.values()))

    if rebuild_check and not problems:
        problems.extend(_rebuild_differences(manifest, py2))
    if problems:
        raise ManifestError(problems)
    return {'build_dir': build_dir, 'version': version, 'variant': manifest.get('variant', 'default'), 'packages': verified,
            'framework': [n for n, r in roles.items() if r == 'framework'][0],
            'example': [n for n, r in roles.items() if r == 'example'][0],
            'historical': historical_manifests(build_dir), 'rebuild_checked': bool(rebuild_check)}


def _rebuild_differences(manifest, py2):
    """Rebuild in a scratch directory inside the workspace and compare; the scratch copy is removed."""
    sys.path.insert(0, HERE)
    try:
        import build_poc
    finally:
        sys.path.pop(0)
    problems = []
    probe = manifest.get('variant') == 'probe'
    topography = manifest.get('variant') == 'g4b_topography'
    expected_version = build_poc.VERSION + (build_poc.PROBE_SUFFIX if probe else (build_poc.TOPOGRAPHY_SUFFIX if topography else ''))
    if manifest.get('variant', 'default') not in ('default', 'probe', 'g4b_topography'):
        problems.append('unknown manifest variant %r' % (manifest.get('variant'),))
    if manifest.get('version') != expected_version:
        problems.append('STALE manifest: version %r != expected %r' % (manifest.get('version'), expected_version))
    scratch = os.path.join(ROOT, 'build', '_manifest_rebuild_%d' % os.getpid())
    if os.path.exists(scratch):
        return ['scratch directory already exists: %s' % scratch]
    try:
        fresh = build_poc.build(scratch, py2 or build_poc.DEFAULT_PY2, None, probe=probe, topography=topography)
        for name, info in sorted(manifest['packages'].items()):
            other = fresh['packages'].get(name)
            if other is None or other['sha256'] != info['sha256']:
                problems.append('STALE manifest: a fresh deterministic build of the current sources gives a different %s' % name)
    except Exception as exc:                                    # build tooling failure: cannot prove freshness
        problems.append('freshness could not be established: %s: %s' % (type(exc).__name__, exc))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return problems


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='Verify the DGI build manifest against the actual packages.')
    ap.add_argument('--build-dir', default=DEFAULT_BUILD_DIR)
    ap.add_argument('--rebuild-check', action='store_true')
    args = ap.parse_args(argv)
    try:
        result = verify_build_dir(args.build_dir, args.rebuild_check)
    except ManifestError as exc:
        for problem in exc.problems:
            print('REJECTED: %s' % problem, file=sys.stderr)
        return 1
    for name, info in sorted(result['packages'].items()):
        print('%s  %s  (%s)' % (info['sha256'], name, info['role']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
