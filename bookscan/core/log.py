"""Debug log for errors that are swallowed on purpose. Silent unless the environment variable JBS_DEBUG is set."""
from __future__ import annotations

import logging
import os

log = logging.getLogger("jbs")

if os.environ.get("JBS_DEBUG"):
    logging.basicConfig(format="%(asctime)s %(name)s %(message)s")
    log.setLevel(logging.DEBUG)
else:
    log.addHandler(logging.NullHandler())


def swallowed(what: str) -> None:
    """Call inside an `except` block: records the exception and lets the caller carry on."""
    log.debug("ignored: %s", what, exc_info=True)
