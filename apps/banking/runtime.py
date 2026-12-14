"""BankAppDemo's profile bound to the shared device and run helpers (for its tests and explore tools)."""
from mda import device as _device
from mda import session as _session
from mda.config import ROOT, load
from mda.evidence import record, save_summary  # noqa: F401  (public names used by the banking tools)

APP = load("banking")
PACKAGE = APP["package"]
device = _device.emulator_adb


def create_run(kind, serial, adb, path=None):
    return _session.create_run(APP, kind, serial, adb, path)


def reset(adb):
    _device.reset(adb, PACKAGE)


def connect(serial):
    return _device.connect(APP, serial)
