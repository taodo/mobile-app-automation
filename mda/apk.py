"""APK identity, checks and installation. The device and the file are the source of truth, never a constant.

    python -m mda.apk check   --app=ID [--apk=PATH]
    python -m mda.apk install --app=ID --serial=emulator-N [--apk=PATH] [--mode=default|fresh|upgrade]

Both print the identity as JSON. Exit code 2 on rejection; a rejected APK changes nothing on the device.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from mda.config import ROOT, SetupError, load

MODES = ('default', 'fresh', 'upgrade')


def sha256(path):
    with Path(path).open('rb') as fh:
        return hashlib.file_digest(fh, 'sha256').hexdigest()


def sdk():
    return Path(os.environ.get('ANDROID_HOME') or r'D:\Android\Sdk')


def aapt2():
    found = sorted(sdk().glob('build-tools/*/aapt2.exe'),
                   key=lambda p: [int(n) for n in re.findall(r'\d+', p.parent.name)])
    if not found:
        raise SetupError(f'aapt2 not found under {sdk()}\\build-tools. Run scripts\\setup.ps1.')
    return found[-1]


def parse_badging(text):
    package = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']*)'", text, re.M)
    if not package:
        raise SetupError('aapt2 reported no package identity.')
    min_sdk = re.search(r"^(?:minSdkVersion|sdkVersion):'(\d+)'", text, re.M)
    native = re.search(r"^native-code: (.+)$", text, re.M)
    found = {'package': package[1], 'version_code': package[2], 'version_name': package[3],
             'min_sdk': int(min_sdk[1]) if min_sdk else 1}
    activity = re.search(r"^launchable-activity: name='([^']+)'", text, re.M)
    if activity:  # absent: nothing a launcher can start
        found['activity'] = activity[1]
    if native:  # absent: no native code, runs on any ABI
        found['abis'] = re.findall(r"'([^']+)'", native[1])
    return found


def inspect(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise SetupError(f'APK not found: {path}')
    try:
        with zipfile.ZipFile(path) as archive:
            archive.getinfo('AndroidManifest.xml')
    except (zipfile.BadZipFile, KeyError):
        raise SetupError(f'Not an APK (no readable AndroidManifest.xml): {path}') from None
    proc = subprocess.run([str(aapt2()), 'dump', 'badging', str(path)], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=120)
    if proc.returncode:
        raise SetupError(f'aapt2 rejected {path}: {proc.stderr.strip()[:400]}')
    return {**parse_badging(proc.stdout), 'sha256': sha256(path), 'path': str(path)}


def check(config, path=None):
    """No path: the default build, pinned by hash. A path: any build of the same package."""
    found = inspect(path or ROOT / config['apk'])
    if found['package'] != config['package']:
        raise SetupError(f"Wrong APK for {config['app_id']}: package is {found['package']}, "
                         f"expected {config['package']}")
    if path is None and found['sha256'] != config['apk_sha256']:
        raise SetupError(f"Default APK hash differs from the tested build pinned in app.json: {found['sha256']}")
    return found


class Adb:
    def __init__(self, serial):
        if not re.fullmatch(r'emulator-\d+', serial):
            raise SetupError(f'Installs are restricted to an Android emulator, not {serial!r}.')
        self.base = [str(sdk() / 'platform-tools' / 'adb.exe'), '-s', serial]

    def run(self, *args):
        """(exit code, stdout, stderr)"""
        proc = subprocess.run([*self.base, *args], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=300)
        return proc.returncode, proc.stdout, proc.stderr

    def __call__(self, *args):
        code, out, err = self.run(*args)
        if code:
            raise SetupError(f"adb {' '.join(args)} failed: {(err or out).strip()[:600]}")
        return out


def installed_version(adb, package):
    """(versionName, versionCode) of the installed package, or None."""
    dump = adb('shell', 'dumpsys', 'package', package)
    name = re.search(r'(?m)^\s*versionName=(\S+)', dump)
    code = re.search(r'(?m)^\s*versionCode=(\d+)', dump)
    return (name[1], code[1]) if name and code else None


def installed_identity(adb, package):
    """What is on the device now, hashed there. adb: callable returning stdout."""
    version = installed_version(adb, package)
    base = next((ln.strip().removeprefix('package:') for ln in adb('shell', 'pm', 'path', package).splitlines()
                 if ln.strip().endswith('base.apk')), None) if version else None
    if not base:
        raise SetupError(f'Package {package} is not installed.')
    digest = (adb('shell', 'sha256sum', base).split() or [''])[0]
    if not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise SetupError(f'Could not hash the installed APK of {package}.')
    return {'package': package, 'version_name': version[0], 'version_code': version[1], 'sha256': digest,
            'build': f'{version[0]} ({version[1]})'}


def install(config, adb, path=None, mode='default'):
    if mode not in MODES:
        raise SetupError(f"Unknown install mode '{mode}'. Use: {', '.join(MODES)}")
    found = check(config, path)
    package = config['package']
    api = int(adb('shell', 'getprop', 'ro.build.version.sdk').strip())
    if found['min_sdk'] > api:
        raise SetupError(f"APK needs API {found['min_sdk']}, the emulator has API {api}.")
    if found.get('abis'):  # checked here because a fresh install removes the old app before installing
        supported = adb('shell', 'getprop', 'ro.product.cpu.abilist').strip().split(',')
        if not set(found['abis']) & set(supported):
            raise SetupError(f"APK has native code for {', '.join(found['abis'])}; "
                             f"the emulator supports {', '.join(supported)}.")
    before = installed_version(adb, package)
    if mode == 'upgrade':
        if not before:
            raise SetupError(f'Nothing to upgrade: {package} is not installed.')
        if int(found['version_code']) <= int(before[1]):
            raise SetupError(f"Not an upgrade: installed versionCode {before[1]}, APK has {found['version_code']}.")
    if mode == 'fresh' and before:
        adb('uninstall', package)  # only ever the selected demo package
    code, out, err = adb.run('install', '-r', found['path'])
    if code or 'Success' not in out:
        hint = '' if mode == 'fresh' else ' Nothing was uninstalled; -InstallMode fresh replaces the app and its data.'
        raise SetupError(f'APK install failed: {(out + err).strip()[:600]}{hint}')
    identity = installed_identity(adb, package)
    for key in ('version_name', 'version_code', 'sha256'):
        if identity[key] != found[key]:
            raise SetupError(f'Installed {key} is {identity[key]}, the APK has {found[key]}.')
    return {**identity, 'path': found['path'], 'install_mode': mode,
            'previous_build': f'{before[0]} ({before[1]})' if before else None}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('check', 'install'))
    parser.add_argument('--app', required=True)
    parser.add_argument('--apk')
    parser.add_argument('--serial')
    parser.add_argument('--mode', default='default')
    args = parser.parse_args(argv)
    try:
        config = load(args.app)
        if args.action == 'check':
            result = check(config, args.apk)
        else:
            result = install(config, Adb(args.serial or ''), args.apk, args.mode)
        print(json.dumps(result))
    except (SetupError, subprocess.SubprocessError, OSError) as err:
        print(f'APK ERROR: {err}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
