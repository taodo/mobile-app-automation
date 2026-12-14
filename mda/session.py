"""Run metadata shared by both pytest adapters: APK identity and selected/executed cases."""
import json
import os

from mda.apk import installed_identity
from mda.catalog import case_id
from mda.config import SetupError


def identity(adb, package):
    """Identity read from the device; it must be the build the runner said it installed."""
    found = installed_identity(adb, package)
    expected = os.environ.get('MDA_APK_SHA256')
    if expected and expected != found['sha256']:
        raise SetupError(f"Installed APK {found['sha256']} is not the one the runner installed ({expected}).")
    return found


def apk_meta(found):
    meta = {'build': found['build'], 'apk_sha256': found['sha256'], 'package': found['package'],
            'installed': f"versionName={found['version_name']}", 'version_code': found['version_code']}
    for key, env in (('apk_path', 'MDA_APK'), ('install_mode', 'MDA_INSTALL_MODE')):
        if os.environ.get(env):
            meta[key] = os.environ[env]
    return meta


def selection_meta(items):
    """What pytest is about to run, plus what the user asked for."""
    meta = {'selected_tests': [i.name for i in items], 'selected_case_ids': [case_id(i) for i in items]}
    if os.environ.get('MDA_SELECTION'):
        asked = json.loads(os.environ['MDA_SELECTION'])
        meta['selection'] = {k: asked.get(k) for k in ('suite', 'case', 'filter')}
    return meta


def executed_meta(results):
    """results: summary.json rows. A skipped test was selected but not executed."""
    return {'executed_case_ids': [r['case'] for r in results if r['status'] != 'SKIPPED']}
