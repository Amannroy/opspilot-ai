"""Return freed heap memory to the operating system (glibc `malloc_trim`).

glibc keeps memory that Python and ONNX Runtime have freed, for reuse, so the process's resident
size stays at its peak. On a 512 MB host that matters: loading the embedding model peaks ~80 MB
above what it keeps using (measured: 427 MB -> 349 MB after a trim). Trimming at quiet points
(after the model loads, after each investigation) gives that memory back. It changes no data and
is a no-op where glibc is not available (Windows, macOS, musl).
"""

import ctypes
import ctypes.util
import logging

logger = logging.getLogger(__name__)


def _load_trim():  # noqa: ANN202
    try:
        name = ctypes.util.find_library("c")
        return ctypes.CDLL(name).malloc_trim if name else None
    except (OSError, AttributeError):
        return None


_malloc_trim = _load_trim()


def release_free_memory() -> bool:
    """True if memory was handed back to the OS (glibc only). Never raises."""
    if _malloc_trim is None:
        return False
    try:
        return bool(_malloc_trim(0))
    except Exception:  # pragma: no cover - defensive: memory housekeeping must never break a request
        logger.exception("malloc_trim failed")
        return False
