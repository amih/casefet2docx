"""Ensure the Microsoft Visual C++ 2015-2022 x64 Redistributable is present.

PyInstaller bundles the few vcruntime DLLs Python itself needs, so the exe
will usually start regardless. But some native wheels (PyMuPDF, Pillow, lxml)
can fail at import time on a truly clean Windows install that lacks the full
VC++ runtime. This module detects it and, if missing, downloads and installs
it (elevated, silently). It is intentionally best-effort and never raises —
any failure just logs a warning and lets the app continue.
"""

import logging
import os
import sys
import tempfile

logger = logging.getLogger(__name__)

# Official evergreen Microsoft link, always the latest 14.x x64 redistributable.
VCREDIST_URL = 'https://aka.ms/vs/17/release/vc_redist.x64.exe'


def _is_windows() -> bool:
    return sys.platform == 'win32'


def is_vcredist_installed() -> bool:
    """True if the VC++ 2015-2022 x64 runtime is registered, or if we cannot
    tell (non-Windows / registry unavailable) — in which case we assume yes
    and skip the install."""
    if not _is_windows():
        return True
    try:
        import winreg
    except ImportError:
        return True

    # The runtime registers under this key for both 64-bit and WOW views.
    subkeys = [
        r'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',
        r'SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',
    ]
    for sk in subkeys:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sk) as key:
                installed, _ = winreg.QueryValueEx(key, 'Installed')
                if installed:
                    return True
        except OSError:
            continue
    return False


def _download(url: str, dest: str) -> bool:
    import urllib.request
    try:
        logger.info(f'downloading VC++ redistributable from {url}')
        with urllib.request.urlopen(url, timeout=60) as resp, open(dest, 'wb') as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
        return os.path.getsize(dest) > 0
    except Exception as e:
        logger.warning(f'VC++ download failed: {e}')
        return False


def _run_installer_elevated(path: str) -> bool:
    """Launch the installer with UAC elevation and wait for it to finish.
    Returns True on exit code 0 (success) or 3010 (success, reboot needed)."""
    try:
        import ctypes
        from ctypes import wintypes

        SEE_MASK_NOCLOSEPROCESS = 0x00000040
        SW_SHOW = 5

        class SHELLEXECUTEINFO(ctypes.Structure):
            _fields_ = [
                ('cbSize', wintypes.DWORD),
                ('fMask', ctypes.c_ulong),
                ('hwnd', wintypes.HWND),
                ('lpVerb', wintypes.LPCWSTR),
                ('lpFile', wintypes.LPCWSTR),
                ('lpParameters', wintypes.LPCWSTR),
                ('lpDirectory', wintypes.LPCWSTR),
                ('nShow', ctypes.c_int),
                ('hInstApp', wintypes.HINSTANCE),
                ('lpIDList', ctypes.c_void_p),
                ('lpClass', wintypes.LPCWSTR),
                ('hkeyClass', wintypes.HKEY),
                ('dwHotKey', wintypes.DWORD),
                ('hIcon', wintypes.HANDLE),
                ('hProcess', wintypes.HANDLE),
            ]

        sei = SHELLEXECUTEINFO()
        sei.cbSize = ctypes.sizeof(sei)
        sei.fMask = SEE_MASK_NOCLOSEPROCESS
        sei.lpVerb = 'runas'  # triggers UAC elevation prompt
        sei.lpFile = path
        sei.lpParameters = '/install /quiet /norestart'
        sei.nShow = SW_SHOW

        if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
            logger.warning('VC++ installer elevation was declined or failed')
            return False

        # Wait for the installer process to complete.
        ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 0xFFFFFFFF)
        code = wintypes.DWORD()
        ctypes.windll.kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(sei.hProcess)
        rc = code.value
        if rc in (0, 3010):
            logger.info(f'VC++ redistributable installed (exit {rc})')
            return True
        logger.warning(f'VC++ installer exited with code {rc}')
        return False
    except Exception as e:
        logger.warning(f'VC++ installer launch failed: {e}')
        return False


def ensure_vcredist(ask=None) -> bool:
    """Best-effort: make sure the VC++ runtime is present, installing it if not.

    `ask(title, message) -> bool` is an optional confirmation callback (e.g. a
    tkinter messagebox.askyesno). If omitted, the install proceeds without
    asking. Returns True if the runtime is present (already or after install),
    False if it is still missing. Never raises.
    """
    try:
        if is_vcredist_installed():
            return True

        logger.info('VC++ 2015-2022 x64 runtime not detected')
        if ask is not None:
            proceed = ask(
                'Missing component',
                'Casefet2Docx needs the Microsoft Visual C++ Runtime, which is '
                'not installed on this PC.\n\nDownload and install it now? '
                '(about 25 MB, requires administrator approval)',
            )
            if not proceed:
                logger.info('user declined VC++ install')
                return False

        dest = os.path.join(tempfile.gettempdir(), 'vc_redist.x64.exe')
        if not _download(VCREDIST_URL, dest):
            return False
        ok = _run_installer_elevated(dest)
        try:
            os.remove(dest)
        except OSError:
            pass
        return ok or is_vcredist_installed()
    except Exception as e:
        logger.warning(f'ensure_vcredist error (ignored): {e}')
        return False
