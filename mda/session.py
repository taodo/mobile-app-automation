"""Run metadata of any app: creation, APK identity, selected/executed cases."""
import json
import os
from pathlib import Path

from mda.apk import installed_identity
from mda.catalog import case_id, persona_name
from mda.config import ROOT, SetupError
from mda.evidence import Run, new_run_id, now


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
    meta = {'selected_tests': [i.name for i in items], 'selected_case_ids': [case_id(i) for i in items],
            'selected_personas': {i.name: persona_name(i) for i in items}}
    if os.environ.get('MDA_SELECTION'):
        asked = json.loads(os.environ['MDA_SELECTION'])
        meta['selection'] = {k: asked.get(k) for k in ('suite', 'case', 'filter')}
        meta['selection']['persona'] = asked.get('persona', 'standard')
        if 'case_ids' in asked:
            meta['planned_case_ids'] = asked['case_ids']
    return meta


def executed_meta(results):
    """results: summary.json rows. A skipped test was selected but not executed."""
    return {'executed_case_ids': [r['case'] for r in results if r['status'] != 'SKIPPED']}


def memory_root():
    return Path(os.environ.get('MDA_MEMORY') or ROOT / 'memory')


def create_run(profile, kind, serial, adb, path=None):
    """Run folder with the identity of the build installed on the device."""
    run = Run(Path(path).name if path else new_run_id(kind), path)
    run.meta(app_id=profile['app_id'], kind=kind, ai_involved=kind == 'exploratory', model_calls=0, started_at=now(),
             finished_at=None, pytest_exit=None, package=profile['package'], build=None, apk_sha256=None,
             device={'serial': serial})
    run.meta(**apk_meta(identity(adb, profile['package'])), device={
        'serial': serial,
        'android': adb('shell', 'getprop', 'ro.build.version.release').strip(),
        'api': adb('shell', 'getprop', 'ro.build.version.sdk').strip(),
        'model': adb('shell', 'getprop', 'ro.product.model').strip(),
    })
    return run
