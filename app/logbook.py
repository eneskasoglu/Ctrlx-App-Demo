# SPDX-FileCopyrightText: Bosch Rexroth AG
#
# SPDX-License-Identifier: MIT

"""Write messages to the ctrlX logbook (systemd journal), see samples-python/logbook"""

import logging

LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
}

_log = logging.getLogger("ctrlx-app-demo")
_log.setLevel(logging.DEBUG)
_log.propagate = False

try:
    from cysystemd import journal
    _log.addHandler(journal.JournaldLogHandler())
    JOURNAL_AVAILABLE = True
except Exception as error:  # e.g. no journald on the build machine
    print("WARNING Logbook: journald not available:", error, flush=True)
    JOURNAL_AVAILABLE = False


def write(level: str, message: str) -> str:
    """write a message with the given level to the logbook

    Args:
        level (str): debug, info, warning, error or critical
        message (str): text of the logbook entry

    Returns:
        str: result text
    """
    log_level = LEVELS.get(str(level).lower())
    if log_level is None:
        return "INVALID_LEVEL"

    message = str(message).strip()
    if len(message) <= 0:
        return "INVALID_VALUE"

    print("LOGBOOK", level.upper(), message, flush=True)

    if not JOURNAL_AVAILABLE:
        return "OK (console only, journald not available)"

    _log.log(log_level, message)
    return "OK"
