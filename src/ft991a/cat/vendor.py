"""The project's own CAT commands that the client may send: registered vendor **reads**.

ADR 0006 puts the project's commands in the Y* and W* codes, which the stock firmware
does not use; ``docs/cat/vendor-commands.md`` is the registry. The client may send the
read form (``YI;``) of a registered command whose status is *proposed* or *released* and
whose forms include a read. Every other form of a vendor code (a set, a parameter, lower
case) stays refused, and so does every *reserved* code. A test keeps this table in step
with the registry.

A stock radio answers a vendor read with ``?;``. The conformance suite therefore treats
``?;`` as "not in this build", not as a failure.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping

#: Registered vendor read commands: code to the full answer frame the registry defines.
VENDOR_READS: Final[Mapping[str, re.Pattern[str]]] = {
    "YI": re.compile(r"YI\d{2}[0-9A-Z-]{8};"),
    "YL": re.compile(r"YL(0\d|1[0-5]);"),
    "YN": re.compile(r"YN[0-3];"),
    "YS": re.compile(r"YS[01](0\d\d|100)[012]\d\d;"),
    "YX": re.compile(r"YX[01];"),
}


def read_frame(code: str) -> str:
    """The only frame the client sends for vendor code ``code``."""
    return f"{code};"
