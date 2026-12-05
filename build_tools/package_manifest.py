# -*- coding: utf-8 -*-
"""Verified view of the DGI framework build manifest.

``verify_build_dir`` never regenerates or edits anything: it reads ``manifest.json`` and the framework
``.wotmod`` of a build directory, recomputes every hash and returns the identity only when manifest and
archive agree. Rejected (``ManifestError``): a missing or unreadable manifest, anything but exactly one
package, an unexpected file in the directory, an archive whose SHA-256, size, entry set or per-entry hashes
differ from the manifest, duplicate or unsafe zip entries, a ``meta.xml`` that disagrees with the manifest,
and - optionally (``rebuild=True``) - a manifest that differs from a fresh deterministic rebuild made in a
scratch directory (compared and discarded).

Usage: python build_tools/package_manifest.py [BUILD_DIR] [--rebuild] [--py2 PATH]
"""
from __future__ import print_function

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)


class ManifestError(Exception):
    pass


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def verify_build_dir(build_dir, rebuild=False, py2=None):
    import build as builder
    manifest_path = os.path.join(build_dir, 'manifest.json')
    try:
        with open(manifest_path, 'rb') as handle:
            manifest = json.loads(handle.read().decode('utf-8'))
    except (IOError, OSError, ValueError) as exc:
        raise ManifestError('cannot read %s: %s' % (manifest_path, exc))
    packages = manifest.get('packages')
    if not isinstance(packages, dict) or sorted(packages) != [builder.PACKAGE_FILE]:
        raise ManifestError('the manifest must list exactly one package: %s' % builder.PACKAGE_FILE)
    present = sorted(os.listdir(build_dir))
    if present != ['manifest.json', builder.PACKAGE_FILE]:
        raise ManifestError('unexpected content in the build directory: %s' % present)
    entry = packages[builder.PACKAGE_FILE]
    with open(os.path.join(build_dir, builder.PACKAGE_FILE), 'rb') as handle:
        raw = handle.read()
    if _sha256(raw) != entry.get('sha256') or len(raw) != entry.get('size'):
        raise ManifestError('package hash or size differs from the manifest (stale manifest)')
    with zipfile.ZipFile(os.path.join(build_dir, builder.PACKAGE_FILE)) as archive:
        if archive.testzip() is not None:
            raise ManifestError('archive integrity failure')
        names = [i.filename for i in archive.infolist()]
        if len(set(names)) != len(names):
            raise ManifestError('duplicate archive entries')
        if sorted(names) != sorted(entry['files']):
            raise ManifestError('archive entries differ from the manifest')
        problems = builder.check_paths(dict((n, b'') for n in names))
        if problems:
            raise ManifestError('; '.join(problems))
        for info in archive.infolist():
            data = archive.read(info)
            expected = entry['files'][info.filename]
            if _sha256(data) != expected['sha256'] or len(data) != expected['size']:
                raise ManifestError('entry %s differs from the manifest' % info.filename)
        meta = ET.fromstring(archive.read('meta.xml'))
        identity = (meta.findtext('id'), meta.findtext('version'))
    if identity != (builder.PACKAGE_ID, manifest.get('version')):
        raise ManifestError('meta.xml identity %r does not match the manifest' % (identity,))
    if rebuild:
        scratch = tempfile.mkdtemp(prefix='dgi_manifest_')
        try:
            fresh = builder.build(scratch, py2)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        if fresh['packages'] != packages or fresh['version'] != manifest['version']:
            raise ManifestError('the manifest differs from a fresh deterministic rebuild')
    return {'id': identity[0], 'version': identity[1], 'sha256': entry['sha256'], 'size': entry['size'],
            'entries': len(names)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('build_dir', nargs='?', default=os.path.join(ROOT, 'build', 'framework'))
    parser.add_argument('--rebuild', action='store_true')
    parser.add_argument('--py2', default=None)
    args = parser.parse_args(argv)
    try:
        result = verify_build_dir(os.path.abspath(args.build_dir), args.rebuild, args.py2)
    except (ManifestError, Exception) as exc:
        print('VERIFY FAILED: %s' % exc, file=sys.stderr)
        return 1
    print('%(id)s %(version)s sha256=%(sha256)s size=%(size)d entries=%(entries)d' % result)
    return 0


if __name__ == '__main__':
    sys.exit(main())
