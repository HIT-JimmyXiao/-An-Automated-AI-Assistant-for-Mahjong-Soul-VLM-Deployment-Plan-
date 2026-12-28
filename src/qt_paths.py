"""Keep Qt 5 Python wheels usable in virtual environments with Unicode paths."""
import os
from pathlib import Path

import PyQt5


def configure_qt():
    # Qt's embedded prefix can replace non-Latin characters with '?' on Windows.
    # Use the paths from the current wheel only, leaving conda layouts intact.
    root = Path(PyQt5.__file__).resolve().parent / 'Qt5'
    core = root / 'bin' / 'Qt5Core.dll'
    if core.is_file() and not str(root).isascii():
        # The PyQt5 wheel embeds a Latin-1 qt.conf during QtCore import if
        # it finds Qt5 beside PyQt5.__file__. Let Qt resolve the prefix from
        # its own DLL instead. Restore package metadata before importing UI.
        package_file = PyQt5.__file__
        try:
            PyQt5.__file__ = str(core)
            from PyQt5 import QtCore
        finally:
            PyQt5.__file__ = package_file
    locations = {
        'QT_PLUGIN_PATH': root / 'plugins',
        'QT_QPA_PLATFORM_PLUGIN_PATH': root / 'plugins' / 'platforms',
        'QTWEBENGINEPROCESS_PATH': root / 'bin' / 'QtWebEngineProcess.exe',
        'QTWEBENGINE_RESOURCES_PATH': root / 'resources',
        'QTWEBENGINE_LOCALES_PATH': root / 'translations' / 'qtwebengine_locales',
    }
    for name, path in locations.items():
        if path.exists():
            os.environ[name] = str(path)
