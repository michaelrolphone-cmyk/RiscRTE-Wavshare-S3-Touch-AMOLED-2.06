#!/usr/bin/env python3
"""Admit the exact flattened source union without changing historical inputs."""
import hashlib
import os
from pathlib import Path
import stat
import subprocess

BASE = '31ef3e34ffafddd4bb1a6ff4ed6e0f91236f6bb8'
CAPTURE = '788cfa532e06fb9661412dd3df174adc16daac3c'
PRODUCT = '07cb64541edc54dc88de65e98a619b59b16a82bc'
LOGGING_BASE = '9a98e763d783d795fc441b50adabe80d03341ed8'
ROOT = Path(__file__).resolve().parents[1]
NEW = {'scripts/consolidated_wave_source.py', 'tests/test_consolidated_wave_source.py',
       'docs/consolidation/20261022.json', '.github/workflows/consolidated-wave.yml'}
# This immutable snapshot contains the exact dormant source archive and its
# read-only evidence retention workflow. It does not admit new active sources.
HISTORY_CAPTURE = '65d4bff3062af4d50e1b6880fce9d391f1c38210'
HISTORY_WORKFLOW = '.github/workflows/preserve-native-evidence.yml'
HISTORY_PREFIX = 'docs/waveshare-source-history/'
# The original inputs expired after the pinned retention run. Admit only
# this transition to retrieval of the same nested ZIPs from that run.
ORIGINAL_WORKFLOW = ('100644', '095b7c3c173888db3cb2edf2751b694c02ad6d4a')
RETENTION_FILES = {
    HISTORY_WORKFLOW: ('100644', '61c85e958da3d5cbe499f22448d67cbd7f8d2a22'),
    'scripts/recover_native_evidence.py': ('100644', 'b60770a69952b3612b440b7bf61b8e812101cb10'),
    'tests/test_recover_native_evidence.py': ('100644', '40833b2527226ccd7649d9b4c26ffe8dbd98f3cd'),
}
# Constrain the one main-branch profile test correction to its exact transition.
# Neither the product profile nor an arbitrary revision of the test is admitted.
PROFILE_TEST = 'tests/test_native_idf61_profile.py'
ORIGINAL_TEST = ('100644', '8950160b9a3952d8a0d9672f9197952de851747d')
CORRECTED_TEST = ('100644', '538c4306141f976aafcf9371a3d0f887079c68eb')
INTEGRATION = NEW | {'scripts/qualify_t039_wave_product.py',
    'scripts/qualify_t039_xtensa_relocations.py', 'tests/test_t039_wave_product.py',
    '.github/workflows/t039-wave-product.yml', '.github/workflows/t039-xtensa-relocation.yml',
    'scripts/package_serial_logging.py', 'scripts/package_serial_lifetime.py',
    'scripts/serial_logging_release.py', 'scripts/run_serial_logging_native_ci.sh',
    '.github/workflows/serial-logging-native.yml'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(root, *args):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_REPLACE_OBJECTS='1', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(['git', '-C', str(root), '--work-tree='+str(Path(root).resolve()),
        '-c', 'core.fsmonitor=false', '-c', 'core.ignoreStat=false', '-c', 'gc.auto=0',
        '-c', 'maintenance.auto=false', '-c', 'core.excludesFile='+os.devnull, *args], env=env)


def inventory(root, revision):
    result = {}
    for row in git(root, 'ls-tree', '-rz', revision).split(b'\0'):
        if not row: continue
        info, path = row.split(b'\t', 1)
        mode, kind, blob = info.decode().split()
        require(kind == 'blob', 'Unexpected non-file source')
        result[path.decode()] = (mode, blob)
    return result


def history_inventory(tree):
    return {path: entry for path, entry in tree.items()
            if path.startswith(HISTORY_PREFIX) or path == HISTORY_WORKFLOW}


def validate_trees(base, capture, current, history):
    additions = set(capture) - set(base)
    require(len(additions) == 49 and set(base) <= set(capture), 'Original capture coverage differs')
    require(all(capture[p] == entry for p, entry in base.items()), 'Original capture changes main')
    require(not (set(history) & (set(capture) | NEW)), 'History overlaps original source')
    require(set(current) == set(capture) | NEW | set(history) | set(RETENTION_FILES),
            'Missing or unadmitted source path')
    require(history.get(HISTORY_WORKFLOW) == ORIGINAL_WORKFLOW, 'Original workflow differs')
    for path, identity in RETENTION_FILES.items():
        require(current[path] == identity, 'Archived source or workflow differs: ' + path)
    for path, identity in history.items():
        if path != HISTORY_WORKFLOW:
            require(current[path] == identity, 'Archived source or workflow differs: ' + path)
    require(base.get(PROFILE_TEST) == ORIGINAL_TEST and current.get(PROFILE_TEST) == CORRECTED_TEST,
            'Unexpected native profile test identity')
    for path, identity in capture.items():
        if path != PROFILE_TEST and path not in INTEGRATION:
            require(current[path] == identity, 'Preserved source differs: ' + path)
    require(all(current[p][0] in ('100644', '100755') for p in INTEGRATION), 'Invalid integration mode')


def validate_working(root, current):
    root = Path(root).resolve()
    for name, (expected_mode, expected_blob) in current.items():
        path = root / name
        require(path.resolve().is_relative_to(root), 'Source escapes checkout: '+name)
        mode = path.lstat().st_mode
        require(stat.S_ISREG(mode), 'Nonregular working source: '+name)
        actual_mode = '100755' if mode & stat.S_IXUSR else '100644'
        data = path.read_bytes()
        blob = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        require((actual_mode, blob) == (expected_mode, expected_blob), 'Working source differs: '+name)


def clean(root, expected=None):
    root = Path(root).resolve()
    require(Path(git(root, 'rev-parse', '--show-toplevel').decode().strip()).resolve() == root,
            'Redirected source checkout')
    require(all(row.startswith(b'H ') for row in git(root, 'ls-files', '-v').splitlines()),
            'Hidden index source entry')
    require(not git(root, 'status', '--porcelain', '--untracked-files=all', '--ignore-submodules=none').strip(),
            'Dirty source checkout')
    head = git(root, 'rev-parse', 'HEAD').decode().strip()
    require(expected is None or head == expected, 'Wrong source head')
    current = inventory(root, 'HEAD')
    validate_working(root, current)
    # Only byte-verified root output rules may exclude untracked inputs.
    exclusions = ['--exclude-from='+str(root/'.gitignore')] if '.gitignore' in current else []
    require(not git(root, 'ls-files', '--others', *exclusions).strip(),
            'Untracked or locally ignored source entry')
    return head


def validate(root=ROOT, expected=None):
    head = clean(root, expected)
    history = history_inventory(inventory(root, HISTORY_CAPTURE))
    require(len(history) == 72 and HISTORY_WORKFLOW in history, 'Archived source coverage differs')
    validate_trees(inventory(root, BASE), inventory(root, CAPTURE), inventory(root, 'HEAD'), history)
    return head


def product_root():
    path = ROOT / '.source/released-product'
    clean(path, PRODUCT)
    return path


def historical_contract(path, digest):
    # An immutable old recipe remains historical, not an assertion about current main.
    data = git(ROOT, 'show', LOGGING_BASE+':'+path)
    require(hashlib.sha256(data).hexdigest() == digest, 'Historical recipe changed: '+path)


if __name__ == '__main__':
    print(validate())
