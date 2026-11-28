# -*- coding: utf-8 -*-
"""
Distribution (build) identity of the DGI experimental packages - NOT the framework version.
Two independent identifiers exist:
  * ``driftkings_gameface.__version__``  - the DGI framework (source) version;
  * ``BUILD_VERSION`` here               - the experimental distribution label (``0.1.0-poc.N``).
In the source tree ``BUILD_VERSION`` is ``None`` ("not a packaged build"). ``build_tools/build_poc.py`` generates the
packaged module from its single authoritative constant (``VERSION``, the same value it writes to ``meta.xml`` and the
manifest); the verified manifest check compares the packaged value with ``meta.xml``.
"""
BUILD_VERSION = None
