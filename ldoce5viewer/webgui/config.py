"""Configuration for the Flask front-end.

Replaces ``qtgui/config.py`` (which depends on Qt's QReadWriteLock and a
pickle file) with a small thread-safe object backed by ``settings.json``.
The names of the index files are identical to the desktop viewer.
"""

import json
import os
import shutil
import sys
import tempfile
import threading

from .. import __version__
from ..ldoce5.idmreader import is_ldoce5_dir

# Same constant as qtgui/main.py: indexes older than this must be rebuilt.
INDEX_SUPPORTED = "2013.02.25"


def default_index_dir():
    """Where index files and settings are stored.

    Deliberately a *different* directory from the desktop viewer's, so the two
    never overwrite each other.  Point ``--index-dir`` at the desktop
    viewer's data directory to reuse an index that already exists.
    """
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA", "")
        return os.path.join(base, "LDOCE5ViewerWeb")
    if sys.platform.startswith("darwin"):
        return os.path.expanduser("~/Library/Application Support/LDOCE5ViewerWeb")
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "ldoce5viewer-web")


class Config(object):
    tmp_suffix = ".tmp"

    def __init__(self, index_dir=None, data_dir=None):
        self._lock = threading.RLock()
        self._index_dir = os.path.abspath(index_dir or default_index_dir())
        os.makedirs(self._index_dir, exist_ok=True)
        self._override_data_dir = data_dir or None
        self._settings = {}
        self.load()
        self._remove_tmps()

    # ---- persistent settings ------------------------------------------------

    @property
    def _settings_path(self):
        return os.path.join(self._index_dir, "settings.json")

    def load(self):
        with self._lock:
            try:
                with open(self._settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._settings = data if isinstance(data, dict) else {}
            except (IOError, ValueError):
                self._settings = {}

    def save(self):
        with self._lock:
            fd, tmp = tempfile.mkstemp(
                dir=self._index_dir, suffix=self.tmp_suffix, text=True
            )
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._settings, f, indent=2)
            os.replace(tmp, self._settings_path)

    def get(self, key, default=None):
        with self._lock:
            return self._settings.get(key, default)

    def __setitem__(self, key, value):
        with self._lock:
            self._settings[key] = value

    def pop(self, key, default=None):
        with self._lock:
            return self._settings.pop(key, default)

    # ---- paths (same file names as qtgui/config.py) ------------------------

    @property
    def index_dir(self):
        return self._index_dir

    @property
    def data_dir(self):
        """Location of 'ldoce5.data' (CLI/env override wins)."""
        return self._override_data_dir or self.get("dataDir", "")

    @property
    def filemap_path(self):
        return os.path.join(self._index_dir, "filemap.cdb")

    @property
    def variations_path(self):
        return os.path.join(self._index_dir, "variations.cdb")

    @property
    def incremental_path(self):
        return os.path.join(self._index_dir, "incremental.db")

    @property
    def fulltext_hwdphr_path(self):
        return os.path.join(self._index_dir, "fulltext_hp")

    @property
    def fulltext_defexa_path(self):
        return os.path.join(self._index_dir, "fulltext_de")

    @property
    def scan_tmp_path(self):
        return os.path.join(self._index_dir, "scan" + self.tmp_suffix)

    def _remove_tmps(self):
        for name in os.listdir(self._index_dir):
            if name.endswith(self.tmp_suffix):
                path = os.path.join(self._index_dir, name)
                try:
                    if os.path.isfile(path):
                        os.remove(path)
                    elif os.path.isdir(path):
                        shutil.rmtree(path)
                except OSError:
                    pass

    # ---- index state ---------------------------------------------------------

    def index_files_exist(self):
        return (
            os.path.isfile(self.filemap_path)
            and os.path.isfile(self.incremental_path)
            and os.path.isdir(self.fulltext_hwdphr_path)
            and os.path.isdir(self.fulltext_defexa_path)
        )

    def check_index(self):
        """Port of ``MainWindow._check_index``.

        Returns ``(ok, reason)``.  *reason* is a human readable message when
        the index must be (re)created.
        """
        data_dir = self.data_dir
        version = self.get("versionIndexed")
        if not data_dir:
            return (
                False,
                "This application has to construct an index database "
                "before you can use it (it takes 3-10 minutes).",
            )
        if not self.index_files_exist():
            return False, "The index database has not been created yet."
        if version is not None and version < INDEX_SUPPORTED:
            return (
                False,
                "The format of the index files has been changed. "
                "Please recreate the index database.",
            )
        if not is_ldoce5_dir(data_dir):
            return (
                False,
                "The 'ldoce5.data' folder is not found at '{0}'. "
                "Please recreate the index database.".format(data_dir),
            )
        return True, ""

    def remove_index_files(self):
        """Port of ``IndexingThread._remove_all``."""

        def rm(path):
            if os.path.exists(path):
                if os.path.isfile(path):
                    os.remove(path)
                else:
                    shutil.rmtree(path)

        rm(self.filemap_path)
        rm(self.incremental_path)
        rm(self.variations_path)
        rm(self.fulltext_defexa_path)
        rm(self.fulltext_hwdphr_path)


def discover_sources():
    """Port of ``IndexerDialog._discoverSource`` (Windows default locations)."""
    paths = []
    try:
        import winreg

        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\NSIS_ldoce5")
        try:
            (value, ty) = winreg.QueryValueEx(k, "Install_Dir")
            if ty == 1:
                paths.append(os.path.join(value, "ldoce5.data"))
        finally:
            winreg.CloseKey(k)
    except Exception:
        pass

    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        if var in os.environ:
            paths.append(
                os.path.join(os.environ[var], "Longman", "LDOCE5", "ldoce5.data")
            )

    env = os.environ.get("LDOCE5_DATA_DIR")
    if env:
        paths.insert(0, env)

    for p in paths:
        if is_ldoce5_dir(p):
            return p
    return ""


__all__ = ["Config", "default_index_dir", "discover_sources", "__version__"]
