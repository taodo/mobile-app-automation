"""Regressions for the independent review of the M1 correctness fixes."""
import pytest

from mda import catalog
from mda.config import SetupError
from mda.verdict import own_crash

JAVA_OTHER = ("E AndroidRuntime: FATAL EXCEPTION: main\n"
              "E AndroidRuntime: Process: com.other, PID: 1\n"
              "E AndroidRuntime: java.lang.IllegalStateException: foreign\n")
NATIVE_OWN = ("F DEBUG   : *** *** *** *** ***\n"
              "F DEBUG   : pid: 2, tid: 2, name: x  >>> com.own <<<\n"
              "F DEBUG   : signal 11 (SIGSEGV)\n")


def test_native_crash_excludes_another_process():
    found = own_crash(JAVA_OTHER + NATIVE_OWN, "com.own")
    assert "SIGSEGV" in found and "foreign" not in found
    assert own_crash(JAVA_OTHER + NATIVE_OWN, "com.absent") == ""


def test_same_test_name_in_two_files_is_rejected():
    config = {"app_id": "x", "suites": {"a": ["a.py"], "b": ["b.py"]}}
    cases = [{"nodeid": f"{f}::test_same", "file": f, "test": "test_same", "case": case}
             for f, case in (("a.py", "X-1"), ("b.py", "X-2"))]
    with pytest.raises(SetupError, match="Duplicate test name"):
        catalog.registry(config, cases)
