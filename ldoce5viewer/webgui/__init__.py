"""Flask front-end for LDOCE5 Viewer.

Replaces the Qt GUI (``ldoce5viewer.qtgui``); the dictionary reader, the
XML->HTML transformers and the search indexes are the original modules.
"""

from . import compat  # noqa: F401  (must come before ldoce5.idmreader is imported)
from .app import create_app, main

__all__ = ["create_app", "main"]
