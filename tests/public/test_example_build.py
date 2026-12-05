# -*- coding: utf-8 -*-
"""Static checks of the example build tool and of the example sources (Python 3 development tool; the real build with
Python 2.7 and the reproducibility comparison run in the tests/run_tests.py ``build`` step)."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.version_info[0] >= 3:
    sys.path.insert(0, os.path.join(ROOT, 'build_tools'))
    import build  # noqa: E402
    import build_examples  # noqa: E402

    def descriptor(name):
        return build_examples.load_descriptor(os.path.join(ROOT, 'examples', name))

    def plan(name):
        """Archive entries of an example with a stub in place of the compiled module (no Python 2.7 needed)."""
        folder = os.path.join(ROOT, 'examples', name)
        desc = descriptor(name)
        files = {'meta.xml': build_examples.meta_xml(desc),
                 'res/scripts/client/gui/mods/%s.pyc' % desc['python']: b'\x03\xf3'}
        ns = desc['gameface_namespace']
        for sub, target in (('resources', 'res/gui/gen_resources/'), ('gameface', 'res/gui/gameface/mods/%s/' % ns)):
            for item in build_examples._listdir_files(os.path.join(folder, sub)):
                files[target + item] = build_examples.read_text_bytes(os.path.join(folder, sub, item))
        py_text = build_examples.read_text_bytes(os.path.join(folder, 'python', desc['python'] + '.py')).decode('utf-8')
        layouts = [layout['id'] for item in build_examples._listdir_files(os.path.join(folder, 'resources'))
                   for layout in json.loads(files['res/gui/gen_resources/' + item].decode('utf-8'))]
        return desc, files, {'layout_ids': layouts, 'py_text': py_text}

    class ExampleSourceTests(unittest.TestCase):
        def test_exactly_two_examples_with_the_documented_identities(self):
            folders = [os.path.basename(f) for f in build_examples.discover()]
            self.assertEqual(folders, ['battle', 'hangar'])
            self.assertEqual(descriptor('hangar')['id'], 'net.driftkings.gameface.example.hangar')
            self.assertEqual(descriptor('battle')['id'], 'net.driftkings.gameface.example.battle')

        def test_identities_and_namespaces_are_unique_and_distinct_from_the_framework(self):
            descs, facts = [], []
            for name in ('hangar', 'battle'):
                desc, files, fact = plan(name)
                self.assertEqual(build_examples.check_example(desc, files, fact), [], name)
                descs.append(desc)
                facts.append(fact)
            self.assertEqual(build_examples.check_unique(descs, facts), [])
            self.assertNotIn(build.PACKAGE_ID, [d['id'] for d in descs])
            self.assertTrue(all(d['gameface_namespace'] != 'dgi' for d in descs))
            self.assertEqual(sorted(i for f in facts for i in f['layout_ids']),
                             ['R.mods.dgi_example_battle.battle', 'R.mods.dgi_example_hangar.hangar'])

        def test_duplicates_are_detected(self):
            desc, files, fact = plan('hangar')
            self.assertTrue(build_examples.check_unique([desc, dict(desc)], [fact, fact]))

        def test_framework_duplication_forbidden_imports_and_dangling_references_are_detected(self):
            desc, files, fact = plan('hangar')
            for extra in ('res/gui/gameface/mods/dgi/dgi_runtime.js', 'res/gui/gameface/mods/dgi_example_hangar/dgi_runtime.js',
                          'res/scripts/client/driftkings_gameface/__init__.pyc', 'res/gui/gameface/js/index.js'):
                self.assertTrue(build_examples.check_example(desc, dict(files, **{extra: b''}), fact), extra)
            for bad_import in ('import openwg_gameface', 'import driftkings_sessionstats', 'from gui.shared import g_eventBus'):
                changed = dict(fact, py_text=fact['py_text'] + '\n' + bad_import + '\n')
                self.assertTrue(build_examples.check_example(desc, files, changed), bad_import)
            dangling = dict(files)
            dangling['res/gui/gameface/mods/dgi_example_hangar/example.js'] = b"var u = 'coui://gui/gameface/mods/dgi_example_hangar/missing.css';"
            self.assertTrue(any('unresolved' in p for p in build_examples.check_example(desc, dangling, fact)))
            self.assertTrue(build_examples.check_example(desc, files, dict(fact, layout_ids=[])))

        def test_owner_must_equal_the_package_id_and_resource_stay_in_the_namespace(self):
            desc, files, fact = plan('battle')
            wrong_owner = fact['py_text'].replace("OWNER = 'net.driftkings.gameface.example.battle'", "OWNER = 'someone.else'")
            self.assertTrue(build_examples.check_example(desc, files, dict(fact, py_text=wrong_owner)))
            wrong_resource = fact['py_text'].replace("mods/dgi_example_battle/battle", "mods/dgi_example_hangar/hangar")
            self.assertTrue(build_examples.check_example(desc, files, dict(fact, py_text=wrong_resource)))

        def test_examples_use_no_timers_and_no_gameplay_data(self):
            for name in ('hangar', 'battle'):
                for folder, _dirs, names in os.walk(os.path.join(ROOT, 'examples', name)):
                    for item in names:
                        if item.endswith(('.py', '.js', '.html')):
                            with open(os.path.join(folder, item), encoding='utf-8') as handle:
                                text = handle.read()
                            for forbidden in ('setInterval', 'setTimeout', 'requestAnimationFrame', 'XMLHttpRequest', 'fetch(',
                                              'BigWorld', 'avatar', 'arena', 'vehicle', 'urllib', 'socket'):
                                self.assertNotIn(forbidden, text, '%s uses %s' % (item, forbidden))

        def test_battle_page_never_captures_input(self):
            with open(os.path.join(ROOT, 'examples', 'battle', 'gameface', 'example.css'), encoding='utf-8') as handle:
                self.assertIn('pointer-events: none', handle.read())

        def test_framework_package_never_contains_examples(self):
            self.assertNotIn('example', ' '.join(build.ALLOWED))
            for path in ('res/gui/gameface/mods/dgi_example_hangar/example.js', 'res/gui/gen_resources/dgi.example_hangar.json',
                         'res/scripts/client/gui/mods/mod_dgi_example_hangar.pyc', 'examples/hangar/a'):
                self.assertTrue(build.check_paths({'meta.xml': b'', path: b''}), path)   # refused by the framework allow-list
