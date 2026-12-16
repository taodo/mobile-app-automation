"""Contain one Desktop run so Stop only terminates processes in that run.

Uses the suspended launch and job assignment pattern from Adaptive v1.0.0's
Hermes launcher. Kept independent of the configured workspace.
"""
import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import subprocess
import threading

CREATE_SUSPENDED = 0x00000004
CANCEL_EXIT_CODE = 1223


class RunCancelled(Exception):
    """Stop requested while a run was active."""


class RunProcess:
    def __init__(self):
        self.lock = threading.Lock()
        self.cancelled = threading.Event()
        self.job = None
        self.finished = False

    def stop(self):
        with self.lock:
            if self.finished or self.cancelled.is_set():
                return False
            if self.job is not None and not self.kernel.TerminateJobObject(
                self.job, CANCEL_EXIT_CODE
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            self.cancelled.set()
            return True

    def close(self):
        with self.lock:
            self.finished = True
            if self.job is not None:
                self.kernel.CloseHandle(self.job)
                self.job = None

    def check_cancelled(self):
        if self.cancelled.is_set():
            raise RunCancelled()

    @contextmanager
    def start(self, args, **kwargs):
        try:
            with self.lock:
                self.check_cancelled()
                process = self._start_suspended(args, **kwargs)
            with process:
                try:
                    yield process
                except BaseException:
                    with self.lock:
                        self.kernel.TerminateJobObject(self.job, CANCEL_EXIT_CODE)
                    raise
        finally:
            self.close()

    def _start_suspended(self, args, **kwargs):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel.TerminateJobObject.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        resume = ctypes.WinDLL("ntdll").NtResumeProcess
        resume.argtypes = (wintypes.HANDLE,)
        resume.restype = wintypes.LONG
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        self.kernel, self.job = kernel, job
        process = subprocess.Popen(
            args, creationflags=subprocess.CREATE_NO_WINDOW | CREATE_SUSPENDED, **kwargs
        )
        try:
            handle = int(process._handle)
            if not kernel.AssignProcessToJobObject(job, handle):
                raise OSError("Không gắn được tiến trình vào Windows Job. Runner chưa được chạy.")
            if resume(handle):
                raise OSError("Không khởi động được tiến trình runner.")
        except BaseException:
            with process:
                process.kill()
            raise
        return process
