"""An APK the emulator cannot run is rejected before a fresh install removes the old app."""
import pytest

from mda import apk
from mda.config import SetupError

BADGING = "package: name='p' versionCode='2' versionName='2'\nsdkVersion:'19'\n"


def test_badging_reports_native_abis():
    assert 'abis' not in apk.parse_badging(BADGING)
    assert apk.parse_badging(BADGING + "native-code: 'arm64-v8a' 'x86_64'\n")['abis'] == ['arm64-v8a', 'x86_64']


def test_wrong_abi_is_rejected_before_uninstall(monkeypatch):
    found = {'package': 'p', 'version_code': '2', 'version_name': '2', 'min_sdk': 19, 'abis': ['armeabi-v7a']}
    monkeypatch.setattr(apk, 'check', lambda config, path=None: found)
    calls = []

    def adb(*args):
        calls.append(args)
        return '33' if args[-1] == 'ro.build.version.sdk' else 'x86_64,arm64-v8a'

    with pytest.raises(SetupError, match='native code'):
        apk.install({'package': 'p'}, adb, mode='fresh')
    assert not any(args[0] == 'uninstall' for args in calls)
