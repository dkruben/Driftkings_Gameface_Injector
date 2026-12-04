# -*- coding: utf-8 -*-
"""Build the EXPERIMENTAL DGI Phase 2A packages (inside the DGI workspace only).

Outputs (``build/experimental/``):
  net.driftkings.gameface_poc.wotmod      framework: compiled DGI Python + dgi_runtime.js bundle
  net.driftkings.hello_world_poc.wotmod   example: System Monitor + Battle Telemetry mod, gen_resources, Gameface assets
  manifest.json                            file list, SHA-256 hashes, checks performed

Python 3 tool; compiles the client Python with a Python 2.7 interpreter (py_compile).
Nothing is installed anywhere and nothing outside the workspace is written. The Common Test
packages are opened read-only (optional) to check that no declared resource id collides with a
native id.

Usage: python build_tools/build_poc.py [--py2 PATH] [--ct-packages DIR] [--out DIR] [--no-ct-check]
"""
from __future__ import print_function

import argparse
import ast
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PY_SRC = os.path.join(ROOT, 'src', 'python')
JS_SRC = os.path.join(ROOT, 'src', 'gameface')
EXAMPLE = os.path.join(ROOT, 'examples', 'hello_world')
DEFAULT_OUT = os.path.join(ROOT, 'build', 'experimental')
DEFAULT_PROBE_OUT = os.path.join(ROOT, 'build', 'probe')
PROBE_SUFFIX = '-probe'
TOPOGRAPHY_SUFFIX = '-g4b-topography'
DEFAULT_TOPOGRAPHY_OUT = os.path.join(ROOT, 'build', 'g4b_topography')
TOPOGRAPHY_GATE_LINE = 'BATTLE_TOPOGRAPHY_PANEL_ENABLED = False'
PROBE_DIR = os.path.join(EXAMPLE, 'probe')
PROBE_GATE_LINE = 'BATTLE_INPUT_PROBE_ENABLED = False'
PANEL_DIR = os.path.join(EXAMPLE, 'panel')
PANEL_GATE_LINE = 'BATTLE_VISIBLE_PANEL_ENABLED = False'
# Visible Battle panel assets (poc.12): packaged ONLY in the probe variant; the normal package must contain none of them.
PANEL_PACKAGED = {
    'dgi.battle_panel.json': 'res/gui/gen_resources/dgi.battle_panel.json',
    'panel_battle.html': 'res/gui/gameface/mods/dgi/hello_world/panel_battle.html',
    'battle_panel.css': 'res/gui/gameface/mods/dgi/hello_world/battle_panel.css',
    'battle_panel.js': 'res/gui/gameface/mods/dgi/hello_world/battle_panel.js',
    'battle_panel_entry.js': 'res/gui/gameface/mods/dgi/hello_world/battle_panel_entry.js',
    'battle_panel_boot.js': 'res/gui/gameface/mods/dgi/hello_world/battle_panel_boot.js',
}
DEFAULT_PY2 = r'F:\Python27\python.exe'
# Optional read-only native-id collision check; skipped when the directory does not exist. Override with DGI_CT_PACKAGES.
DEFAULT_CT_PACKAGES = os.environ.get('DGI_CT_PACKAGES', r'C:\Games\World_of_Tanks_CT\res\packages')

VERSION = '0.1.0-poc.16'                 # the ONE authoritative distribution label (meta.xml, manifest, build_info)

# Phase 4 / S1 - legacy Battle Telemetry QUARANTINE of the EXPERIMENTAL variants (replay ``--probe`` and ``--g4b-topography``).
# These explicit identities (never a filename pattern) are left out of those two variants only; the normal build keeps its
# packaging (Telemetry code and assets, gate closed). The source files stay in the repository.
QUARANTINED_FRAMEWORK_MODULES = ('driftkings_gameface/adapters/battle_window.py',
                                 'driftkings_gameface/adapters/battle_telemetry.py')
QUARANTINED_EXAMPLE_ASSETS = ('telemetry.css', 'telemetry.js', 'telemetry_battle.html', 'telemetry_boot.js', 'telemetry_entry.js')
QUARANTINED_LAYOUT_ID = 'R.mods.dgi.hello_world.battle'
QUARANTINED_LAYOUT_PATH = 'coui://gui/gameface/mods/dgi/hello_world/telemetry_battle.html'
# The only places in the example source that may still import a quarantined module (inside a function, never at module level).
QUARANTINED_IMPORT_SITES = {'battle_window': 'build_framework', 'battle_telemetry': 'default_telemetry_source'}
FRAMEWORK_ID = 'net.driftkings.gameface_poc'
EXAMPLE_ID = 'net.driftkings.hello_world_poc'
ZIP_DATE = (1980, 1, 1, 0, 0, 0)

# Runtime bundle order matters: runtime.js needs loader.js and lifecycle.js first.
BUNDLE_ORDER = ['core/loader.js', 'core/lifecycle.js', 'core/runtime.js',
                'adapters/dom_host.js', 'adapters/engine_model.js']
BUNDLE_PATH = 'res/gui/gameface/mods/dgi/dgi_runtime.js'

NATIVE_RESOURCE_TYPES = frozenset(['Layout', 'Image', 'String', 'Sound', 'Style', 'Animation',
                                   'Video', 'Area', 'DynamicId', 'Entry'])
LAYOUT_IMPLS = frozenset(['gameface', 'virtual', 'unbound'])
RESOURCE_NAMESPACE = 'R.mods.dgi.hello_world.'
ID_RE = re.compile(r'^R(\.[A-Za-z0-9_]+){2,16}$')

# Paths a package may contain. Anything else (e.g. gui/gameface/js/index.js) is a build error.
FRAMEWORK_ALLOWED = ('res/scripts/client/driftkings_gameface/', 'res/gui/gameface/mods/dgi/dgi_runtime.js')
EXAMPLE_ALLOWED = ('res/scripts/client/gui/mods/mod_dgi_hello_world.pyc', 'res/gui/gen_resources/dgi.hello_world.json',
                   'res/gui/gen_resources/dgi.battle_probe.json', 'res/gui/gameface/mods/dgi/hello_world/probe_battle.html',
                   'res/gui/gen_resources/dgi.battle_panel.json',
                   'res/gui/gameface/mods/dgi/hello_world/')
ALLOWED_IMPORTS_EXAMPLE = frozenset(['json', 'logging', 'driftkings_gameface', 'PlayerEvents', 'BattleReplay'])
FORBIDDEN_IMPORT_PARTS = ('openwg', 'settingslab')
FORBIDDEN_TOPLEVEL = frozenset(['driftkings'])      # SettingsLab's package name
FORBIDDEN_TEXT = re.compile(r'openwg', re.I)
COUI_REF = re.compile(r'coui://gui/gameface/mods/dgi/[A-Za-z0-9_./-]*')


class BuildError(Exception):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_bytes(path):
    with open(path, 'rb') as handle:
        return handle.read()


# ----------------------------------------------------------------------- inputs
def python_sources(base, package):
    result = {}
    root = os.path.join(base, package)
    for folder, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            if name.endswith('.py'):
                full = os.path.join(folder, name)
                result[os.path.relpath(full, base).replace(os.sep, '/')] = full
    if not result:
        raise BuildError('no Python sources under %s' % root)
    return result


def compile_py2(py2, source, display_path):
    """Compile ``source`` with Python 2.7 and return reproducible .pyc bytes (mtime zeroed)."""
    code = ('import py_compile,sys;'
            'py_compile.compile(sys.argv[1], cfile=sys.argv[2], dfile=sys.argv[3], doraise=True)')
    out = source + '.build.pyc'
    try:
        proc = subprocess.Popen([py2, '-c', code, source, out, display_path],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _, err = proc.communicate()
        if proc.returncode != 0:
            raise BuildError('Python 2.7 compile failed for %s: %s' % (display_path, err.decode('utf-8', 'replace')))
        data = bytearray(read_bytes(out))
    finally:
        if os.path.exists(out):
            os.remove(out)
    data[4:8] = b'\x00\x00\x00\x00'      # source mtime: pyc-only imports never check it
    return bytes(data)


BUILD_INFO_SOURCE = (u"# -*- coding: utf-8 -*-\n"
                     u"# GENERATED by build_tools/build_poc.py - distribution identity, not the framework version.\n"
                     u"BUILD_VERSION = %r\n")


def compile_build_info(py2):
    """Compile the generated ``driftkings_gameface/build_info`` module from the single constant ``VERSION``."""
    scratch = os.path.join(ROOT, 'build', '_build_info_tmp_%d' % os.getpid())
    if os.path.exists(scratch):
        raise BuildError('scratch directory already exists: %s' % scratch)
    os.makedirs(scratch)
    try:
        path = os.path.join(scratch, 'build_info.py')
        with io.open(path, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(BUILD_INFO_SOURCE % (str(VERSION),))
        return compile_py2(py2, path, 'driftkings_gameface/build_info.py')
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def py2_version(py2):
    proc = subprocess.Popen([py2, '--version'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out, _ = proc.communicate()
    return out.decode('utf-8', 'replace').strip()


def build_bundle():
    parts = []
    for rel in BUNDLE_ORDER:
        path = os.path.join(JS_SRC, rel.replace('/', os.sep))
        if not os.path.isfile(path):
            raise BuildError('missing JS source: %s' % rel)
        text = read_bytes(path).decode('utf-8').replace('\r\n', '\n')
        parts.append('/* ==== DGI %s ==== */\n%s' % (rel, text))
    banner = '/* DGI runtime bundle %s - EXPERIMENTAL, generated by build_tools/build_poc.py */\n' % VERSION
    return (banner + '\n'.join(parts)).encode('utf-8')


# ------------------------------------------------------------------ validation
def validate_gen_resources(data, native_ids=None):
    """Return a list of error strings for a ``gui/gen_resources`` declaration file."""
    errors = []
    try:
        items = json.loads(data.decode('utf-8'))
    except ValueError as exc:
        return ['invalid JSON (client resource loading would fail): %s' % exc]
    if not isinstance(items, list) or not items:
        return ['root must be a non-empty JSON array']
    seen = set()
    for index, item in enumerate(items):
        where = 'entry %d' % index
        if not isinstance(item, dict):
            errors.append('%s: not an object' % where)
            continue
        for key in ('type', 'id', 'path'):
            if not isinstance(item.get(key), type(u'')) and not isinstance(item.get(key), str):
                errors.append('%s: missing/invalid %r' % (where, key))
        if errors and errors[-1].startswith(where):
            continue
        rid, rtype = item['id'], item['type']
        if rtype not in NATIVE_RESOURCE_TYPES:
            errors.append('%s: unknown type %r (types are case-sensitive)' % (where, rtype))
        if not ID_RE.match(rid):
            errors.append('%s: malformed id %r' % (where, rid))
        if not rid.startswith(RESOURCE_NAMESPACE):
            errors.append('%s: id %r outside the namespace %s' % (where, rid, RESOURCE_NAMESPACE))
        if rid in seen:
            errors.append('%s: duplicate id %r' % (where, rid))
        seen.add(rid)
        if native_ids is not None and rid in native_ids:
            errors.append('%s: id %r collides with a native client resource' % (where, rid))
        if rtype == 'Layout':
            params = item.get('parameters')
            if not isinstance(params, dict) or params.get('impl') not in LAYOUT_IMPLS or not params.get('entrance'):
                errors.append('%s: Layout needs parameters {entrance, impl in %s}' % (where, sorted(LAYOUT_IMPLS)))
            else:
                if params['impl'] == 'gameface' and not (item['path'].startswith('coui://') and item['path'].endswith('.html')):
                    errors.append('%s: gameface Layout path must be a coui:// .html URL' % where)
                if params['impl'] == 'virtual' and not item['path'].startswith('/'):
                    errors.append('%s: virtual Layout path must start with "/"' % where)
    return errors


def load_native_ids(packages_dir):
    """Ids declared by the client itself (read-only)."""
    ids = set()
    names = sorted(n for n in os.listdir(packages_dir) if n.startswith('gui-part') and n.endswith('.pkg'))
    if not names:
        raise BuildError('no gui-part*.pkg in %s' % packages_dir)
    for name in names:
        with zipfile.ZipFile(os.path.join(packages_dir, name), 'r') as archive:
            for info in archive.infolist():
                if info.filename.startswith('gui/gen_resources/') and info.filename.endswith('.json'):
                    for entry in json.loads(archive.read(info.filename).decode('utf-8')):
                        ids.add(entry['id'])
    return ids


def python_imports(source_text):
    names = set()
    for node in ast.walk(ast.parse(source_text)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
    return names


def check_imports(sources, allowed_toplevel=None):
    problems = []
    for rel, full in sorted(sources.items()):
        for name in python_imports(read_bytes(full).decode('utf-8')):
            top = name.split('.')[0]
            low = name.lower()
            if any(part in low for part in FORBIDDEN_IMPORT_PARTS) or top in FORBIDDEN_TOPLEVEL:
                problems.append('%s imports forbidden module %s' % (rel, name))
            if allowed_toplevel is not None and top not in allowed_toplevel:
                problems.append('%s imports %s (not in the example allow-list)' % (rel, name))
    return problems


def filter_quarantined_layout(resources_bytes):
    """Remove EXACTLY the legacy Telemetry layout (id and path both verified) from ``dgi.hello_world.json``; returns the bytes.

    The output keeps the source formatting (``json.dumps(indent=2)`` + newline reproduces the unfiltered file byte for byte).
    """
    items = json.loads(resources_bytes.decode('utf-8'))
    matches = [i for i, item in enumerate(items) if item.get('id') == QUARANTINED_LAYOUT_ID]
    if len(matches) != 1 or items[matches[0]].get('path') != QUARANTINED_LAYOUT_PATH:
        raise BuildError('quarantine: the legacy Telemetry layout %s -> %s is not declared exactly once in dgi.hello_world.json'
                         % (QUARANTINED_LAYOUT_ID, QUARANTINED_LAYOUT_PATH))
    if (json.dumps(items, indent=2) + '\n').encode('utf-8') != resources_bytes:
        raise BuildError('quarantine: dgi.hello_world.json is not in the canonical format; refusing to rewrite it')
    del items[matches[0]]
    return (json.dumps(items, indent=2) + '\n').encode('utf-8')


def check_quarantine(framework_files, example_files, fw_sources, example_source_text):
    """Problems if a quarantined module, asset or layout is (still) referenced where it must not be."""
    problems = []
    for rel in QUARANTINED_FRAMEWORK_MODULES:
        packaged = 'res/scripts/client/' + rel[:-3] + '.pyc'
        if packaged in framework_files or rel in fw_sources:
            problems.append('quarantined module still packaged: %s' % packaged)
    for name in QUARANTINED_EXAMPLE_ASSETS:
        if 'res/gui/gameface/mods/dgi/hello_world/' + name in example_files:
            problems.append('quarantined asset still packaged: %s' % name)
    layout = json.loads(example_files['res/gui/gen_resources/dgi.hello_world.json'].decode('utf-8'))
    if any(item.get('id') == QUARANTINED_LAYOUT_ID for item in layout):
        problems.append('quarantined layout %s still declared' % QUARANTINED_LAYOUT_ID)
    quarantined_modules = set(os.path.basename(rel)[:-3] for rel in QUARANTINED_FRAMEWORK_MODULES)
    for rel, full in sorted(fw_sources.items()):                       # no remaining framework module may import them
        for node in ast.walk(ast.parse(read_bytes(full).decode('utf-8'))):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [(node.module or '').split('.')[-1]] + [alias.name for alias in node.names]
            elif isinstance(node, ast.Import):
                names = [alias.name.split('.')[-1] for alias in node.names]
            if quarantined_modules & set(names):
                problems.append('%s imports a quarantined module' % rel)
    # the example may reference them only through function-level imports at the two known sites (never at module level)
    tree = ast.parse(example_source_text)
    sites = {}
    for func in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for node in ast.walk(func):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split('.')[-1] in quarantined_modules:
                sites.setdefault(node.module.split('.')[-1], set()).add(func.name)
    for node in tree.body:                                             # module-level imports of quarantined modules
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            text = ast.dump(node)
            if any(name in text for name in quarantined_modules):
                problems.append('example imports a quarantined module at module level')
    if dict((k, sorted(v)) for k, v in sites.items()) != dict((k, [v]) for k, v in QUARANTINED_IMPORT_SITES.items()):
        problems.append('example import sites of quarantined modules differ from %r: %r' % (QUARANTINED_IMPORT_SITES, sites))
    for path, data in sorted(list(framework_files.items()) + list(example_files.items())):   # text resources: no orphan reference
        if path.endswith('.pyc') or path == 'meta.xml':
            continue
        text = data.decode('utf-8', 'replace').lower()
        for token in ('telemetry_', 'telemetry.', 'battle_window', 'battle_telemetry'):
            if token in text:
                problems.append('%s still refers to %r' % (path, token))
    return problems


def check_whitelist(files, allowed):
    return ['unexpected path in package: %s' % p for p in sorted(files)
            if not any(p == a or (a.endswith('/') and p.startswith(a)) for a in allowed)]


def check_references(files, universe):
    """Every DGI ``coui://`` URL mentioned must exist in some DGI package.

    A URL ending in ``/`` is a base prefix; quoted asset names in the same file are resolved
    against each base and must exist under at least one of them.
    """
    problems, refs = [], {}
    literal = re.compile(r"['\"]([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:js|css|html))['\"]")
    for path, data in sorted(files.items()):
        if path.endswith('.pyc'):
            continue
        text = data.decode('utf-8', 'replace')
        bases = []
        for url in COUI_REF.findall(text):
            target = 'res/' + url[len('coui://'):]
            if url.endswith('/'):
                bases.append(target)
                continue
            refs.setdefault(path, set()).add(target)
            if target not in universe:
                problems.append('%s references missing resource %s' % (path, url))
        if bases:
            for name in sorted(set(literal.findall(text))):
                found = [b + name for b in bases if (b + name) in universe]
                if found:
                    refs.setdefault(path, set()).add(found[0])
                else:
                    problems.append('%s names asset %r that is not packaged under %s' % (path, name, bases))
    return problems, dict((k, sorted(v)) for k, v in refs.items())


def check_html_sources(files, universe):
    problems = []
    for path, data in sorted(files.items()):
        if path.endswith('.html'):
            for src in re.findall(r'src="([^"]+)"', data.decode('utf-8')):
                if src.startswith('coui://'):
                    if 'res/' + src[len('coui://'):] not in universe:
                        problems.append('%s: script %s not packaged' % (path, src))
                else:
                    problems.append('%s: relative script %s is not allowed' % (path, src))
    return problems


# --------------------------------------------------------------------- packing
def meta_xml(pkg_id, name, description):
    return ("<?xml version='1.0' encoding='utf-8'?>\n<root><id>%s</id><version>%s</version>"
            "<name>%s</name><description>%s</description><author>driftkings</author></root>\n"
            % (pkg_id, VERSION, name, description)).encode('utf-8')


def make_wotmod(path, files):
    """Write a stored (uncompressed) zip with fixed timestamps and sorted entries."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[name])


def verify_archive(path, expected):
    """Re-open the archive and compare every entry with ``expected``; returns the file hashes."""
    with zipfile.ZipFile(path, 'r') as archive:
        bad = archive.testzip()
        if bad is not None:
            raise BuildError('archive integrity failure at %s' % bad)
        names = sorted(i.filename for i in archive.infolist())
        if names != sorted(expected):
            raise BuildError('archive entries differ from the build plan')
        hashes = {}
        for info in archive.infolist():
            if info.compress_type != zipfile.ZIP_STORED:
                raise BuildError('%s is compressed; the client requires stored entries' % info.filename)
            data = archive.read(info.filename)
            if data != expected[info.filename]:
                raise BuildError('content mismatch for %s' % info.filename)
            hashes[info.filename] = {'sha256': sha256(data), 'size': len(data)}
        meta = archive.read('meta.xml').decode('utf-8')
        if '<id>' not in meta or '<version>' not in meta:
            raise BuildError('meta.xml is incomplete')
    return hashes


# ----------------------------------------------------------------------- build
def build(out_dir, py2, ct_packages, probe=False, topography=False):
    """Build the packages. ``probe=True`` builds the DIAGNOSTIC variant (label ``<VERSION>-probe``): the example's single
    gate constant ``BATTLE_INPUT_PROBE_ENABLED`` is switched to True in a temporary copy, and the empty probe document and
    its resource declaration are added. ``topography=True`` builds the EXPERIMENTAL G4b variant (label
    ``<VERSION>-g4b-topography``): ``BATTLE_INPUT_PROBE_ENABLED`` and ``BATTLE_TOPOGRAPHY_PANEL_ENABLED`` are switched to True in
    a temporary copy (the replay-panel gate stays False) and only the visible panel assets are added. The source tree and the
    default build are never changed."""
    if probe and topography:
        raise BuildError('probe and topography are different variants')
    if not probe and not topography:
        return _build(out_dir, py2, ct_packages, False, False)
    original = VERSION
    globals()['VERSION'] = original + (TOPOGRAPHY_SUFFIX if topography else PROBE_SUFFIX)
    try:
        return _build(out_dir, py2, ct_packages, probe, topography)
    finally:
        globals()['VERSION'] = original
        shutil.rmtree(os.path.join(ROOT, 'build', '_probe_src_tmp_%d' % os.getpid()), ignore_errors=True)


def _build(out_dir, py2, ct_packages, probe, topography=False):
    if not os.path.isfile(py2):
        raise BuildError('Python 2.7 interpreter not found: %s' % py2)
    checks = []

    # 1. inputs
    fw_sources = python_sources(PY_SRC, 'driftkings_gameface')
    build_info_key = 'driftkings_gameface/build_info.py'
    if build_info_key not in fw_sources:
        raise BuildError('missing source stub: %s' % build_info_key)
    del fw_sources[build_info_key]            # replaced by the generated module below (never packaged as the stub)
    quarantine = bool(probe or topography)    # Phase 4 / S1: the EXPERIMENTAL variants do not carry the legacy Battle Telemetry
    if quarantine:
        for rel in QUARANTINED_FRAMEWORK_MODULES:
            if rel not in fw_sources:
                raise BuildError('quarantine: expected framework module %s is not in the source tree' % rel)
            del fw_sources[rel]
    example_py = os.path.join(EXAMPLE, 'python', 'mod_dgi_hello_world.py')
    probe_scratch = None
    if probe or topography:
        text = read_bytes(example_py).decode('utf-8')
        gate_re = re.compile(r'(?m)^' + re.escape(PROBE_GATE_LINE) + r'$')
        panel_re = re.compile(r'(?m)^' + re.escape(PANEL_GATE_LINE) + r'$')
        if len(gate_re.findall(text)) != 1 or not re.search(r'(?m)^BATTLE_ACTIVATION_ENABLED = False$', text):
            raise BuildError('the example source must contain exactly one %r and BATTLE_ACTIVATION_ENABLED = False' % PROBE_GATE_LINE)
        if len(panel_re.findall(text)) != 1:
            raise BuildError('the example source must contain exactly one %r' % PANEL_GATE_LINE)
        topo_re = re.compile(r'(?m)^' + re.escape(TOPOGRAPHY_GATE_LINE) + r'$')
        if len(topo_re.findall(text)) != 1:
            raise BuildError('the example source must contain exactly one %r' % TOPOGRAPHY_GATE_LINE)
        probe_scratch = os.path.join(ROOT, 'build', '_probe_src_tmp_%d' % os.getpid())
        if os.path.exists(probe_scratch):
            raise BuildError('scratch directory already exists: %s' % probe_scratch)
        os.makedirs(probe_scratch)
        example_py = os.path.join(probe_scratch, 'mod_dgi_hello_world.py')
        with io.open(example_py, 'w', encoding='utf-8', newline='\n') as handle:
            text = gate_re.sub('BATTLE_INPUT_PROBE_ENABLED = True', text)
            if topography:
                text = topo_re.sub('BATTLE_TOPOGRAPHY_PANEL_ENABLED = True', text)      # the replay-panel gate stays False
            else:
                text = panel_re.sub('BATTLE_VISIBLE_PANEL_ENABLED = True', text)
            handle.write(text)
    gameface_dir = os.path.join(EXAMPLE, 'gameface')
    resources_json = os.path.join(EXAMPLE, 'resources', 'dgi.hello_world.json')
    for required in (example_py, resources_json, gameface_dir):
        if not os.path.exists(required):
            raise BuildError('missing input: %s' % required)
    asset_files = sorted(n for n in os.listdir(gameface_dir) if os.path.isfile(os.path.join(gameface_dir, n)))
    resources_bytes = read_bytes(resources_json)
    if quarantine:
        absent = [n for n in QUARANTINED_EXAMPLE_ASSETS if n not in asset_files]
        if absent:
            raise BuildError('quarantine: expected example assets are missing from the source tree: %s' % absent)
        asset_files = [n for n in asset_files if n not in QUARANTINED_EXAMPLE_ASSETS]
        resources_bytes = filter_quarantined_layout(resources_bytes)
    checks.append('inputs present: %d framework modules, %d example assets' % (len(fw_sources), len(asset_files)))

    # 2. resource declarations (and 10. no native replacement through collisions)
    native_ids = load_native_ids(ct_packages) if ct_packages else None
    errors = validate_gen_resources(resources_bytes, native_ids)
    if errors:
        raise BuildError('gen_resources invalid: ' + '; '.join(errors))
    checks.append('gen_resources valid (%d native ids checked for collisions)' % (len(native_ids) if native_ids else 0)
                  if native_ids else 'gen_resources valid (native collision check skipped)')

    # 3. imports / OpenWG
    problems = check_imports(fw_sources) + check_imports({'mod_dgi_hello_world.py': example_py}, ALLOWED_IMPORTS_EXAMPLE)
    if problems:
        raise BuildError('; '.join(problems))
    checks.append('python imports: no OpenWG/SettingsLab module; example limited to %s' % sorted(ALLOWED_IMPORTS_EXAMPLE))

    # 4. compile
    framework_files = {'meta.xml': meta_xml(FRAMEWORK_ID, 'DGI Gameface PoC (EXPERIMENTAL)',
                                            'EXPERIMENTAL Driftkings Gameface Injector framework - proof of concept, not a release')}
    for rel, full in sorted(fw_sources.items()):
        framework_files['res/scripts/client/' + rel[:-3] + '.pyc'] = compile_py2(py2, full, rel)
    framework_files['res/scripts/client/driftkings_gameface/build_info.pyc'] = compile_build_info(py2)
    framework_files[BUNDLE_PATH] = build_bundle()

    if quarantine:
        example_files = {'meta.xml': meta_xml(EXAMPLE_ID, 'DGI Example PoC: System Monitor (EXPERIMENTAL, Battle Telemetry not packaged)',
                                              'EXPERIMENTAL example consumer of net.driftkings.gameface_poc (hangar System Monitor, '
                                              'diagnostic Battle panel; the legacy Battle Telemetry is not packaged in this variant) '
                                              '- requires that package')}
    else:
        example_files = {'meta.xml': meta_xml(EXAMPLE_ID, 'DGI Example PoC: System Monitor + Battle Telemetry (EXPERIMENTAL)',
                                              'EXPERIMENTAL example consumer of net.driftkings.gameface_poc (hangar System Monitor, '
                                              'battle telemetry disabled by default) - requires that package')}
    example_files['res/scripts/client/gui/mods/mod_dgi_hello_world.pyc'] = compile_py2(py2, example_py, 'gui/mods/mod_dgi_hello_world.py')
    example_files['res/gui/gen_resources/dgi.hello_world.json'] = resources_bytes
    if probe:
        probe_json = os.path.join(PROBE_DIR, 'dgi.battle_probe.json')
        probe_html = os.path.join(PROBE_DIR, 'probe_battle.html')
        for required in (probe_json, probe_html):
            if not os.path.isfile(required):
                raise BuildError('missing probe input: %s' % required)
        errors = validate_gen_resources(read_bytes(probe_json), native_ids)
        if errors:
            raise BuildError('probe gen_resources invalid: ' + '; '.join(errors))
        example_files['res/gui/gen_resources/dgi.battle_probe.json'] = read_bytes(probe_json)
        example_files['res/gui/gameface/mods/dgi/hello_world/probe_battle.html'] = read_bytes(probe_html)
        checks.append('DIAGNOSTIC PROBE variant: BATTLE_INPUT_PROBE_ENABLED rewritten to True in a temporary copy; probe assets added')
        for source_name, packaged in sorted(PANEL_PACKAGED.items()):
            source_path = os.path.join(PANEL_DIR, source_name)
            if not os.path.isfile(source_path):
                raise BuildError('missing visible panel input: %s' % source_path)
            example_files[packaged] = read_bytes(source_path)
        errors = validate_gen_resources(example_files['res/gui/gen_resources/dgi.battle_panel.json'], native_ids)
        if errors:
            raise BuildError('visible panel gen_resources invalid: ' + '; '.join(errors))
        checks.append('VISIBLE PANEL (diagnostic variant only): BATTLE_VISIBLE_PANEL_ENABLED rewritten to True in the same temporary copy; panel document, resource and scripts added')
    elif topography:
        for source_name, packaged in sorted(PANEL_PACKAGED.items()):
            source_path = os.path.join(PANEL_DIR, source_name)
            if not os.path.isfile(source_path):
                raise BuildError('missing visible panel input: %s' % source_path)
            example_files[packaged] = read_bytes(source_path)
        errors = validate_gen_resources(example_files['res/gui/gen_resources/dgi.battle_panel.json'], native_ids)
        if errors:
            raise BuildError('visible panel gen_resources invalid: ' + '; '.join(errors))
        checks.append('EXPERIMENTAL TOPOGRAPHY variant: BATTLE_INPUT_PROBE_ENABLED and BATTLE_TOPOGRAPHY_PANEL_ENABLED rewritten to True in a temporary copy (the replay-panel gate stays False); the unchanged panel document, resource and scripts added; no empty-probe document')
    else:
        leaked = sorted(k for k in example_files if 'panel' in k)
        if leaked:
            raise BuildError('the normal build must not contain visible panel resources: %s' % leaked)
    for name in asset_files:
        example_files['res/gui/gameface/mods/dgi/hello_world/' + name] = read_bytes(os.path.join(gameface_dir, name))
    checks.append('python compiled with %s (pyc mtime zeroed for reproducibility)' % py2_version(py2))

    # 4b. quarantine verification (experimental variants) / packaging preservation (normal build)
    if quarantine:
        problems = check_quarantine(framework_files, example_files, fw_sources, read_bytes(example_py).decode('utf-8'))
        if problems:
            raise BuildError('quarantine check failed: ' + '; '.join(problems))
        checks.append('legacy Battle Telemetry QUARANTINED (explicit identities): modules %s, assets %s, layout %s; no remaining '
                      'reference or import outside the two guarded function-level sites'
                      % ([os.path.basename(r) for r in QUARANTINED_FRAMEWORK_MODULES], list(QUARANTINED_EXAMPLE_ASSETS),
                         QUARANTINED_LAYOUT_ID))
    else:
        kept = [r for r in QUARANTINED_FRAMEWORK_MODULES if 'res/scripts/client/' + r[:-3] + '.pyc' not in framework_files]
        kept += [n for n in QUARANTINED_EXAMPLE_ASSETS if 'res/gui/gameface/mods/dgi/hello_world/' + n not in example_files]
        if kept:
            raise BuildError('the normal build must keep its legacy Telemetry packaging; missing: %s' % kept)
        checks.append('normal build: legacy Battle Telemetry packaging preserved (gate closed; residual risk F-01 documented)')

    # 5/6. whitelist + references + OpenWG text scan
    problems = check_whitelist(dict((k, v) for k, v in framework_files.items() if k != 'meta.xml'), FRAMEWORK_ALLOWED)
    problems += check_whitelist(dict((k, v) for k, v in example_files.items() if k != 'meta.xml'), EXAMPLE_ALLOWED)
    universe = set(framework_files) | set(example_files)
    ref_problems, refs = check_references(dict((k, v) for k, v in list(framework_files.items()) + list(example_files.items())), universe)
    problems += ref_problems
    problems += check_html_sources(example_files, universe)
    seen_ids = {}
    for path, data in sorted(example_files.items()):
        if path.startswith('res/gui/gen_resources/') and path.endswith('.json'):
            for item in json.loads(data.decode('utf-8')):
                if item['id'] in seen_ids:
                    problems.append('resource id %s declared by both %s and %s' % (item['id'], seen_ids[item['id']], path))
                seen_ids[item['id']] = path
    for files in (framework_files, example_files):
        for path, data in files.items():
            if not path.endswith('.pyc') and path != 'meta.xml' and FORBIDDEN_TEXT.search(data.decode('utf-8')):
                problems.append('%s mentions OpenWG' % path)
    if problems:
        raise BuildError('; '.join(problems))
    checks.append('no path outside the whitelist; no gui/gameface/js/index.js; all coui:// references resolve inside the DGI packages')
    checks.append('no "OpenWG" string in packaged JS/JSON/HTML (Python verified through the import AST; docstrings may mention it)')
    cross = sorted(set(t for path, ts in refs.items() if path in example_files for t in ts if t in framework_files))
    checks.append('example depends on framework files: %s' % cross)

    # 7/8. write, verify, hash
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    manifest = {'experimental': True, 'version': VERSION, 'release': False, 'variant': 'probe' if probe else ('g4b_topography' if topography else 'default'),
                'warning': 'EXPERIMENTAL proof of concept; not installed anywhere; no client validation performed',
                'checks': checks, 'packages': {}}
    for pkg_id, files in ((FRAMEWORK_ID, framework_files), (EXAMPLE_ID, example_files)):
        path = os.path.join(out_dir, pkg_id + '.wotmod')
        make_wotmod(path, files)
        hashes = verify_archive(path, files)
        manifest['packages'][pkg_id + '.wotmod'] = {'sha256': sha256(read_bytes(path)), 'size': os.path.getsize(path),
                                                    'files': hashes}
    checks.append('archives verified: testzip OK, entries stored, content equals the build plan')
    with io.open(os.path.join(out_dir, 'manifest.json'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True) + u'\n')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--py2', default=os.environ.get('DGI_PY2', DEFAULT_PY2))
    parser.add_argument('--ct-packages', default=DEFAULT_CT_PACKAGES)
    parser.add_argument('--no-ct-check', action='store_true')
    parser.add_argument('--out', default=None, help='default: build/experimental, or build/probe with --probe')
    parser.add_argument('--probe', action='store_true',
                        help='build the DIAGNOSTIC P1 Battle Input Probe variant (label <version>-probe, separate output directory)')
    parser.add_argument('--g4b-topography', action='store_true', dest='topography',
                        help='build the EXPERIMENTAL Topography-only G4b variant (label <version>-g4b-topography, build/g4b_topography)')
    args = parser.parse_args(argv)
    out = args.out or (DEFAULT_TOPOGRAPHY_OUT if args.topography else (DEFAULT_PROBE_OUT if args.probe else DEFAULT_OUT))
    ct = None if args.no_ct_check or not os.path.isdir(args.ct_packages) else args.ct_packages
    try:
        manifest = build(os.path.abspath(out), args.py2, ct, probe=args.probe, topography=args.topography)
    except BuildError as exc:
        print('BUILD FAILED: %s' % exc, file=sys.stderr)
        return 1
    for name, info in sorted(manifest['packages'].items()):
        print('%s  %s  (%d bytes, %d files)' % (info['sha256'], name, info['size'], len(info['files'])))
    for line in manifest['checks']:
        print('  check: ' + line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
