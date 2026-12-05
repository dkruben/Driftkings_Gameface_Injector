# -*- coding: utf-8 -*-
"""Build the educational DGI example mods (``examples/*``) as separate, independent packages.

Each example directory holds ``example.json`` (identity), ``python/<module>.py`` (the client mod),
``resources/*.json`` (``gui/gen_resources`` layout declarations) and ``gameface/*`` (JS, CSS, HTML).
Output (``--out``, default ``build/examples``): one ``<package id>.wotmod`` per example and
``examples_manifest.json``. The examples are NOT part of the framework package and the framework build
never reads them; they only need the installed DGI framework at runtime.

Checks: descriptor shape, unique package ids / resource namespaces / layout ids / modules / components,
Python 2.7 bytecode, import allow-list (no OpenWG, no other consumer), no framework duplication, resource
references (every ``coui://`` URL and the Python resource key resolve), archive integrity.

Usage: python build_tools/build_examples.py [--py2 PATH] [--out DIR]
"""
from __future__ import print_function

import argparse
import ast
import io
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build as framework_build  # noqa: E402  (reuses the framework build's packing and compile helpers)

BuildError = framework_build.BuildError
ROOT = framework_build.ROOT
EXAMPLES_DIR = os.path.join(ROOT, 'examples')
DEFAULT_OUT = os.path.join(ROOT, 'build', 'examples')
FRAMEWORK_ID = framework_build.PACKAGE_ID                       # an example must never carry this identity
DGI_RUNTIME_URL = 'coui://gui/gameface/mods/dgi/dgi_runtime.js'  # owned by the framework package, not by an example

_ID_RE = re.compile(r'^net\.driftkings\.gameface\.example\.[a-z][a-z0-9_]*$')
_NS_RE = re.compile(r'^[a-z][a-z0-9_]*$')
_MODULE_RE = re.compile(r'^mod_dgi_example_[a-z0-9_]+$')
_DESCRIPTOR_KEYS = ('id', 'version', 'name', 'description', 'author', 'python', 'gameface_namespace', 'resource_namespace')
_ALLOWED_IMPORTS = frozenset(['json', 'logging', 'driftkings_gameface', 'PlayerEvents'])
_FORBIDDEN_TEXT = re.compile(r'openwg|settingslab|sessionstats|session_stats', re.I)
_TEXT_EXT = ('.js', '.css', '.html', '.json')
_URL_RE = re.compile(r'coui://[A-Za-z0-9_\-./]+')


def read_text_bytes(path):
    """File bytes with CRLF normalised to LF, so a Windows checkout packs the same bytes as a Linux one."""
    return framework_build.read_bytes(path).replace(b'\r\n', b'\n')


def discover(examples_dir=None):
    base = examples_dir or EXAMPLES_DIR
    if not os.path.isdir(base):
        raise BuildError('examples directory not found: %s' % base)
    found = [os.path.join(base, n) for n in sorted(os.listdir(base)) if os.path.isfile(os.path.join(base, n, 'example.json'))]
    if not found:
        raise BuildError('no example with an example.json under %s' % base)
    return found


def load_descriptor(folder):
    with io.open(os.path.join(folder, 'example.json'), encoding='utf-8') as handle:
        desc = json.load(handle)
    label = os.path.basename(folder)
    if not isinstance(desc, dict) or sorted(desc) != sorted(_DESCRIPTOR_KEYS):
        raise BuildError('%s: example.json must contain exactly %s' % (label, ', '.join(_DESCRIPTOR_KEYS)))
    if not all(isinstance(desc[k], type(u'')) and desc[k] for k in _DESCRIPTOR_KEYS):
        raise BuildError('%s: every example.json value must be a non-empty string' % label)
    if not _ID_RE.match(desc['id']) or desc['id'] == FRAMEWORK_ID:
        raise BuildError('%s: invalid package id %r' % (label, desc['id']))
    if not _NS_RE.match(desc['gameface_namespace']) or desc['gameface_namespace'] == 'dgi':
        raise BuildError('%s: invalid gameface namespace %r' % (label, desc['gameface_namespace']))
    if desc['resource_namespace'] != 'mods/' + desc['gameface_namespace']:
        raise BuildError('%s: resource_namespace must be mods/<gameface_namespace>' % label)
    if not _MODULE_RE.match(desc['python']):
        raise BuildError('%s: python module must match %s' % (label, _MODULE_RE.pattern))
    return desc


def _constants(source_text, names):
    """Module-level ``NAME = 'literal'`` assignments of a Python source (no execution)."""
    values = {}
    for node in ast.parse(source_text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in names and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                values[node.targets[0].id] = node.value.value
    return values


def _listdir_files(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if os.path.isfile(os.path.join(folder, n)))


def meta_xml(desc):
    return ("<?xml version='1.0' encoding='utf-8'?>\n<root><id>%s</id><version>%s</version><name>%s</name>"
            "<description>%s</description><author>%s</author></root>\n" % (
                desc['id'], desc['version'], desc['name'], desc['description'], desc['author'])).encode('utf-8')


def collect(folder, desc, py2):
    """Return ``(files, facts)``: archive entries and the facts needed for the cross-example checks."""
    files = {'meta.xml': meta_xml(desc)}
    py_name = desc['python'] + '.py'
    if _listdir_files(os.path.join(folder, 'python')) != [py_name]:
        raise BuildError('%s: python/ must contain exactly %s' % (desc['id'], py_name))
    py_path = os.path.join(folder, 'python', py_name)
    py_text = read_text_bytes(py_path).decode('utf-8')
    files['res/scripts/client/gui/mods/%s.pyc' % desc['python']] = framework_build.compile_py2(py2, py_path, 'gui/mods/' + py_name)
    ns = desc['gameface_namespace']
    layout_ids, problems = [], []
    for name in _listdir_files(os.path.join(folder, 'resources')):
        if not (name.startswith('dgi.example_') and name.endswith('.json')):
            problems.append('resources/%s: declaration files must be named dgi.example_*.json' % name)
            continue
        data = read_text_bytes(os.path.join(folder, 'resources', name))
        files['res/gui/gen_resources/' + name] = data
        for layout in json.loads(data.decode('utf-8')):
            layout_ids.append(layout.get('id'))
            if layout.get('type') != 'Layout' or not str(layout.get('id', '')).startswith('R.mods.%s.' % ns):
                problems.append('%s: layout %r is outside R.mods.%s.' % (name, layout.get('id'), ns))
    for name in _listdir_files(os.path.join(folder, 'gameface')):
        files['res/gui/gameface/mods/%s/%s' % (ns, name)] = read_text_bytes(os.path.join(folder, 'gameface', name))
    if problems:
        raise BuildError('%s: %s' % (desc['id'], '; '.join(problems)))
    return files, {'layout_ids': layout_ids, 'py_text': py_text}


def check_example(desc, files, facts):
    """Static checks of one example; returns a list of problem strings."""
    problems = []
    ns = desc['gameface_namespace']
    prefixes = ('res/scripts/client/gui/mods/mod_dgi_example_', 'res/gui/gen_resources/dgi.example_',
                'res/gui/gameface/mods/%s/' % ns)
    for path in sorted(files):
        if path == 'meta.xml':
            continue
        if path.startswith('/') or '\\' in path or '..' in path.split('/') or '//' in path:
            problems.append('unsafe archive path: %s' % path)
        elif not path.startswith(prefixes):
            problems.append('unexpected path in package: %s' % path)
        elif 'driftkings_gameface' in path or path.endswith('dgi_runtime.js') or 'gui/gameface/js/index.js' in path or path.endswith('.py'):
            problems.append('framework content must not be duplicated in an example: %s' % path)
    for node in ast.walk(ast.parse(facts['py_text'])):
        modules = []
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules = [node.module]
        for name in modules:
            if name.split('.')[0] not in _ALLOWED_IMPORTS:
                problems.append('%s imports %s (allowed: %s)' % (desc['python'], name, ', '.join(sorted(_ALLOWED_IMPORTS))))
    for path, data in sorted(files.items()):
        if path.endswith(_TEXT_EXT) and _FORBIDDEN_TEXT.search(data.decode('utf-8')):
            problems.append('%s mentions a forbidden dependency' % path)
    if _FORBIDDEN_TEXT.search(facts['py_text']):
        problems.append('%s mentions a forbidden dependency' % desc['python'])
    # Resource references: every coui:// URL must resolve inside this package (or be the framework runtime).
    texts = [data.decode('utf-8') for path, data in files.items() if path.endswith(_TEXT_EXT)] + [facts['py_text']]
    base = _constants(facts['py_text'], ('BASE_URL',)).get('BASE_URL', '')
    urls = set(base + name for name in re.findall(r"BASE_URL \+ '([^']+)'", facts['py_text']))
    for text in texts:
        urls.update(u for u in _URL_RE.findall(text) if not u.endswith('/'))   # a trailing '/' is a prefix, resolved above
    for url in sorted(urls):
        if url != DGI_RUNTIME_URL and 'res/' + url[len('coui://'):] not in files:
            problems.append('unresolved resource reference: %s' % url)
    consts = _constants(facts['py_text'], ('OWNER', 'COMPONENT', 'RESOURCE'))
    if consts.get('OWNER') != desc['id']:
        problems.append('Python OWNER %r must equal the package id %r' % (consts.get('OWNER'), desc['id']))
    resource = consts.get('RESOURCE')
    if not resource or not resource.startswith(desc['resource_namespace'] + '/'):
        problems.append('Python RESOURCE %r is outside %s/' % (resource, desc['resource_namespace']))
    elif 'R.' + resource.replace('/', '.') not in facts['layout_ids']:
        problems.append('Python RESOURCE %r has no declared layout id' % resource)
    if not facts['layout_ids']:
        problems.append('no layout declared')
    return problems


def check_unique(descs, all_facts):
    problems = []
    for key in ('id', 'gameface_namespace', 'resource_namespace', 'python'):
        values = [d[key] for d in descs]
        if len(set(values)) != len(values):
            problems.append('duplicate %s across examples' % key)
    ids = [i for facts in all_facts for i in facts['layout_ids']]
    if len(set(ids)) != len(ids):
        problems.append('duplicate layout id across examples')
    components = [_constants(f['py_text'], ('COMPONENT',)).get('COMPONENT') for f in all_facts]
    if None in components or len(set(components)) != len(components):
        problems.append('component names must be present and unique across examples')
    return problems


def verify_archive(path, expected, desc):
    with zipfile.ZipFile(path, 'r') as archive:
        if archive.testzip() is not None:
            raise BuildError('archive integrity failure in %s' % path)
        names = [i.filename for i in archive.infolist()]
        if len(set(names)) != len(names) or sorted(names) != sorted(expected):
            raise BuildError('archive entries differ from the build plan: %s' % path)
        hashes = {}
        for info in archive.infolist():
            data = archive.read(info.filename)
            if info.compress_type != zipfile.ZIP_STORED or data != expected[info.filename]:
                raise BuildError('archive entry %s is compressed or differs from the plan' % info.filename)
            hashes[info.filename] = {'sha256': framework_build.sha256(data), 'size': len(data)}
        meta = archive.read('meta.xml').decode('utf-8')
        if '<id>%s</id>' % desc['id'] not in meta or '<version>%s</version>' % desc['version'] not in meta:
            raise BuildError('meta.xml does not carry the identity of %s' % desc['id'])
    return hashes


def build(out_dir, py2=None, examples_dir=None):
    py2 = py2 or framework_build.DEFAULT_PY2
    if not os.path.isfile(py2):
        raise BuildError('Python 2.7 interpreter not found: %s (set DGI_PY2 or pass --py2)' % py2)
    folders = discover(examples_dir)
    descs = [load_descriptor(f) for f in folders]
    planned, all_facts, problems = [], [], []
    for folder, desc in zip(folders, descs):
        files, facts = collect(folder, desc, py2)
        problems.extend('%s: %s' % (desc['id'], p) for p in check_example(desc, files, facts))
        planned.append(files)
        all_facts.append(facts)
    problems.extend(check_unique(descs, all_facts))
    if problems:
        raise BuildError('; '.join(problems))
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    packages = {}
    for desc, files in zip(descs, planned):
        name = desc['id'] + '.wotmod'
        path = os.path.join(out_dir, name)
        framework_build.make_wotmod(path, files)
        hashes = verify_archive(path, files, desc)
        packages[name] = {'id': desc['id'], 'version': desc['version'],
                          'sha256': framework_build.sha256(framework_build.read_bytes(path)),
                          'size': os.path.getsize(path), 'files': hashes}
    manifest = {'checks': ['unique package ids, resource namespaces, layout ids, modules and components',
                           'python compiled with %s' % framework_build.py2_version(py2),
                           'imports limited to %s' % ', '.join(sorted(_ALLOWED_IMPORTS)),
                           'no framework content, OpenWG or other consumer references',
                           'every coui:// reference and the Python resource key resolve',
                           'archives verified: testzip, no duplicates, stored entries, content equals the plan'],
                'framework_package': FRAMEWORK_ID, 'packages': packages}
    with io.open(os.path.join(out_dir, 'examples_manifest.json'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True) + u'\n')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--py2', default=framework_build.DEFAULT_PY2)
    parser.add_argument('--out', default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        manifest = build(os.path.abspath(args.out), args.py2)
    except BuildError as exc:
        print('EXAMPLE BUILD FAILED: %s' % exc, file=sys.stderr)
        return 1
    for name, info in sorted(manifest['packages'].items()):
        print('%s  %s  (%d bytes, %d files)' % (info['sha256'], name, info['size'], len(info['files'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
