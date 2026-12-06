"""Lazily-opened searchers shared by all requests.

Mirrors the ``_lazy`` properties of ``qtgui/main.py`` (``_incremental``,
``_fts_hwdphr``, ``_fts_defexa``) and the ``LDOCE5`` object that
``qtgui/access.py`` creates.  The original modules are used unchanged.
"""

import threading

from .. import incremental
from ..ldoce5 import LDOCE5

INCREMENTAL_LIMIT = 500  # qtgui/main.py: _INCREMENTAL_LIMIT
FTS_HWDPHR_LIMIT = 10000  # qtgui/main.py: _FTS_HWDPHR_LIMIT


class SearchUnavailable(Exception):
    """The index is missing/broken or Whoosh is not installed."""


class Services(object):
    def __init__(self, config):
        self.config = config
        self._lock = threading.RLock()
        # incremental.Searcher keeps a shared mmap cursor (seek/read), so
        # concurrent searches must be serialised.
        self._incr_lock = threading.Lock()
        self._incr = None
        self._hp = None
        self._de = None

    # -- lifecycle -------------------------------------------------------------

    def close(self):
        """Port of ``MainWindow._unload_searchers``."""
        with self._lock:
            for obj in (self._incr, self._hp, self._de):
                if obj is not None:
                    try:
                        obj.close()
                    except Exception:
                        pass
            self._incr = self._hp = self._de = None

    # -- dictionary content ------------------------------------------------------

    def ldoce5(self):
        # LDOCE5 opens/closes the archive files per call, so a fresh,
        # cheap instance per request is thread-safe.
        return LDOCE5(self.config.data_dir or "", self.config.filemap_path)

    # -- incremental search --------------------------------------------------------

    def _incremental(self):
        with self._lock:
            if self._incr is None:
                try:
                    self._incr = incremental.Searcher(self.config.incremental_path)
                except (EnvironmentError, incremental.IndexError):
                    raise SearchUnavailable(
                        "The incremental search index has not been created "
                        "yet or broken."
                    )
            return self._incr

    def incremental_search(self, key, limit=INCREMENTAL_LIMIT):
        searcher = self._incremental()
        try:
            with self._incr_lock:
                return searcher.search(key, limit=limit)
        except (EnvironmentError, incremental.IndexError):
            self.close()
            raise SearchUnavailable(
                "The incremental search index has not been created yet or broken."
            )

    # -- full-text search -------------------------------------------------------------

    def _fulltext(self, which):
        attr = "_hp" if which == "hp" else "_de"
        with self._lock:
            obj = getattr(self, attr)
            if obj is not None:
                return obj

            try:
                from .. import fulltext
            except ImportError as e:  # Whoosh missing
                raise SearchUnavailable("Whoosh is not available: {0}".format(e))

            path = (
                self.config.fulltext_hwdphr_path
                if which == "hp"
                else self.config.fulltext_defexa_path
            )
            try:
                obj = fulltext.Searcher(path, self.config.variations_path)
            except (EnvironmentError, fulltext.IndexError):
                raise SearchUnavailable(
                    "The full-text search index has not been created yet or broken."
                )
            setattr(self, attr, obj)
            return obj

    def fts_hwdphr(self):
        return self._fulltext("hp")

    def fts_defexa(self):
        return self._fulltext("de")

    def fulltext_search(
        self, query, filters=None, itemtypes=(), limit=FTS_HWDPHR_LIMIT + 1
    ):
        searcher = self.fts_hwdphr()
        collector = searcher.make_collector(limit)
        return searcher.search(
            collector, query_str1=query, query_str2=filters, itemtypes=itemtypes
        )

    def correct(self, word, limit=5):
        return list(self.fts_hwdphr().correct(word, limit))
