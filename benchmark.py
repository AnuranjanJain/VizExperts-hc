"""Measure sample runtime and peak resident memory in a fresh process."""

import ctypes
import os
import platform
import time
from pathlib import Path


def peak_megabytes() -> float:
    if os.name != "nt":
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return float(rss / (1024**2 if platform.system() == "Darwin" else 1024))

    from ctypes import wintypes

    class ProcessMemory(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    info = ProcessMemory()
    info.cb = ctypes.sizeof(info)
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    read = ctypes.windll.psapi.GetProcessMemoryInfo
    read.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
    if not read(kernel.GetCurrentProcess(), ctypes.byref(info), info.cb):
        raise OSError("Could not read process peak working set")
    return float(info.PeakWorkingSetSize / 1024**2)


if __name__ == "__main__":
    from app import DEFAULT_ARCHIVE
    from samples import load_samples

    archive = Path(os.getenv("VIZEXPERT_ARCHIVE", str(DEFAULT_ARCHIVE)))
    start = time.perf_counter()
    samples = load_samples(archive)
    print(f"{platform.platform()} | {os.cpu_count()} logical CPUs")
    print({key: result["size"] for key, result in samples.items()})
    print(f"{len(samples)} cases in {time.perf_counter() - start:.2f} s")
    print(f"Peak process memory: {peak_megabytes():.1f} MiB")
