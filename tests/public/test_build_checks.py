# -*- coding: utf-8 -*-
"""Checks of the standalone build and the manifest verifier (Python 3 development tools; no Python 2.7 needed here).
The full build with Python 2.7 and the deterministic rebuild are run by tests/run_tests.py as the ``build`` step."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.version_info[0] >= 3:
    sys.path.insert(0, os.path.join(ROOT, 'build_tools'))
    import build  # noqa: E402
    import package_manifest  # noqa: E402

    GOOD = {'meta.xml': b'x', build.BUNDLE_PATH: b'/* js */',
            'res/scripts/client/driftkings_gameface/__init__.pyc': b'\x03\xf3'}

    class BuildCheckTests(unittest.TestCase):
        def test_identity_and_bundle_inputs(self):
            self.assertEqual((build.PACKAGE_ID, build.VERSION), ('net.driftkings.gameface', '0.1.0'))
            self.assertEqual(build.PACKAGE_FILE, 'net.driftkings.gameface.wotmod')
            self.assertNotIn('poc', build.PACKAGE_ID + build.VERSION)
            for rel in build.BUNDLE_ORDER:
                self.assertTrue(os.path.isfile(os.path.join(build.JS_SRC, rel)), rel)
            self.assertIn('core/keymap.js', build.BUNDLE_ORDER)
            self.assertEqual(build.BUNDLE_PATH, 'res/gui/gameface/mods/dgi/dgi_runtime.js')  # coui://gui/gameface/mods/dgi/dgi_runtime.js

        def test_version_source_matches_the_build_version(self):
            sources = build.python_sources(build.PY_SRC, 'driftkings_gameface')
            self.assertEqual(build.check_version_source(sources), [])

        def test_path_checks_accept_the_framework_layout_only(self):
            self.assertEqual(build.check_paths(GOOD), [])
            for bad in ('res/scripts/client/driftkings_gameface/adapters/battle_probe.pyc',
                        'res/scripts/client/driftkings_gameface/adapters/battle_telemetry.pyc',
                        'res/scripts/client/driftkings_gameface/x.py',
                        'res/gui/gameface/js/index.js', 'examples/hangar/a.js', '../evil', '/abs',
                        'res/scripts/client/driftkings_gameface/../x.pyc', 'res\\gui\\x', 'res/other/file.txt'):
                self.assertTrue(build.check_paths(dict(GOOD, **{bad: b''})), bad)

        def test_import_and_text_checks(self):
            scratch = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, scratch)
            for name, text in (('a.py', 'import openwg_gameface\n'), ('b.py', 'from driftkings.core import x\n'),
                               ('c.py', 'import json\nfrom . import y\n')):
                with open(os.path.join(scratch, name), 'w') as handle:
                    handle.write(text)
            problems = build.check_imports(dict((n, os.path.join(scratch, n)) for n in ('a.py', 'b.py', 'c.py')))
            self.assertEqual(len(problems), 2)
            self.assertTrue(build.check_text({build.BUNDLE_PATH: b'var x = "OpenWG";'}))
            self.assertEqual(build.check_text({build.BUNDLE_PATH: b'var x;'}), [])

        def test_archive_writer_and_verifier(self):
            scratch = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, scratch)
            files = dict(GOOD, **{'meta.xml': build.meta_xml()})
            path = os.path.join(scratch, 'a.wotmod')
            build.make_wotmod(path, files)
            self.assertEqual(sorted(build.verify_archive(path, files)), sorted(files))
            with zipfile.ZipFile(path) as archive:
                self.assertEqual({i.date_time for i in archive.infolist()}, {build.ZIP_DATE})
            first = build.read_bytes(path)
            build.make_wotmod(path, files)
            self.assertEqual(first, build.read_bytes(path))            # deterministic
            with self.assertRaises(build.BuildError):
                build.verify_archive(path, dict(files, extra=b''))
            with self.assertRaises(build.BuildError):
                build.verify_archive(path, dict(files, **{build.BUNDLE_PATH: b'changed'}))
            compressed = os.path.join(scratch, 'c.wotmod')
            with zipfile.ZipFile(compressed, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name in files:
                    archive.writestr(name, files[name])
            with self.assertRaises(build.BuildError):
                build.verify_archive(compressed, files)
            duplicate = os.path.join(scratch, 'd.wotmod')
            with zipfile.ZipFile(duplicate, 'w', zipfile.ZIP_STORED) as archive:
                for name in files:
                    archive.writestr(name, files[name])
                with self.assertWarns(UserWarning):
                    archive.writestr('meta.xml', files['meta.xml'])
            with self.assertRaises(build.BuildError):
                build.verify_archive(duplicate, files)
            wrong_meta = dict(files, **{'meta.xml': build.meta_xml().replace(b'0.1.0', b'9.9.9')})
            build.make_wotmod(path, wrong_meta)
            with self.assertRaises(build.BuildError):
                build.verify_archive(path, wrong_meta)

        def test_manifest_verifier_accepts_a_consistent_directory_and_rejects_tampering(self):
            scratch = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, scratch)
            files = dict(GOOD, **{'meta.xml': build.meta_xml()})
            path = os.path.join(scratch, build.PACKAGE_FILE)
            build.make_wotmod(path, files)
            hashes = build.verify_archive(path, files)
            raw = build.read_bytes(path)
            manifest = {'version': build.VERSION, 'packages': {build.PACKAGE_FILE: {
                'sha256': build.sha256(raw), 'size': len(raw), 'files': hashes}}}
            manifest_path = os.path.join(scratch, 'manifest.json')

            def write(data):
                with open(manifest_path, 'w') as handle:
                    json.dump(data, handle)
            write(manifest)
            self.assertEqual(package_manifest.verify_build_dir(scratch)['id'], 'net.driftkings.gameface')
            stale = json.loads(json.dumps(manifest))
            stale['packages'][build.PACKAGE_FILE]['sha256'] = '0' * 64
            write(stale)
            with self.assertRaises(package_manifest.ManifestError):
                package_manifest.verify_build_dir(scratch)
            two = json.loads(json.dumps(manifest))
            two['packages']['other.wotmod'] = two['packages'][build.PACKAGE_FILE]
            write(two)
            with self.assertRaises(package_manifest.ManifestError):
                package_manifest.verify_build_dir(scratch)
            write(manifest)
            with open(os.path.join(scratch, 'stray.txt'), 'w') as handle:
                handle.write('x')
            with self.assertRaises(package_manifest.ManifestError):
                package_manifest.verify_build_dir(scratch)

if __name__ == '__main__':
    unittest.main()
