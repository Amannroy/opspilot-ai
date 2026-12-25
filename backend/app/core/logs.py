"""Logging helpers that never write user content.

`logger.exception()` prints the exception MESSAGE, and some messages quote input values
(for example a Pydantic validation error shows the offending data). For crashes in code
that handles investigations we log only the exception TYPE and the traceback's code
locations (file, line, function, source line), which is enough to debug and contains no
user input.
"""

import logging
import traceback


def log_crash(logger: logging.Logger, message: str, error: BaseException, **ids: str) -> None:
    frames = "".join(traceback.format_tb(error.__traceback__))
    context = " ".join(f"{k}={v}" for k, v in ids.items())
    logger.error("%s (%s) %s\n%s", message, type(error).__name__, context, frames.rstrip())
