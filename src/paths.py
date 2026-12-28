"""Locations relative to this checkout and trusted CUDA installation directories."""
import os
from pathlib import Path
import site
import sys

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent if SRC.name == 'src' else SRC
MODEL = ROOT / 'model'
LIVE = ROOT / 'live'
DOCS = ROOT / 'docs' if SRC != ROOT else ROOT


def cuda_dirs():
    """Do not probe unrelated environments, arbitrary PATH entries or the CWD."""
    candidates = []
    for name in ('RIICHI_CUDA_BIN', 'CUDA_PATH', 'CUDA_HOME'):
        value = os.environ.get(name)
        if value and Path(value).is_absolute():
            candidates.append(Path(value) if name == 'RIICHI_CUDA_BIN' else Path(value) / 'bin')
    candidates.append(Path(sys.prefix) / 'Library' / 'bin')
    roots = site.getsitepackages()
    if site.ENABLE_USER_SITE:
        roots.append(site.getusersitepackages())
    for root in map(Path, roots):
        candidates.append(root / 'torch' / 'lib')
        for pkg in ('cuda_nvrtc', 'cuda_runtime', 'cublas', 'cudnn', 'cufft', 'curand'):
            candidates.append(root / 'nvidia' / pkg / 'bin')
    return tuple(p for p in dict.fromkeys(candidates) if p.is_absolute() and p.is_dir())


def nvrtc_pair():
    """Find CUDA 12 NVRTC and its matching builtins in the same installation."""
    for directory in cuda_dirs():
        rtc = directory / 'nvrtc64_120_0.dll'
        if rtc.is_file():
            builtins = list(directory.glob('nvrtc-builtins64_12*.dll'))
            if len(builtins) == 1:
                return rtc, builtins[0]
    raise FileNotFoundError('CUDA 12 NVRTC not found. Install requirements-gpu.txt '
                            'or set RIICHI_CUDA_BIN to the CUDA 12 DLL directory.')
