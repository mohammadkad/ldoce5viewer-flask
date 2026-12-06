"""Compatibility shims for running the original (unmodified) ldoce5 modules
on modern Python versions.

``ldoce5/idmreader.py`` uses ``configparser.SafeConfigParser`` and
``readfp()``; both were removed in Python 3.12.  Rather than editing the
original module, restore the two names here.  This module must be imported
*before* ``ldoce5.idmreader`` (``webgui/__init__.py`` does so).
"""

import configparser

if not hasattr(configparser, "SafeConfigParser"):
    configparser.SafeConfigParser = configparser.ConfigParser

if not hasattr(configparser.RawConfigParser, "readfp"):

    def _readfp(self, fp, filename=None):
        return self.read_file(fp, filename)

    configparser.RawConfigParser.readfp = _readfp
