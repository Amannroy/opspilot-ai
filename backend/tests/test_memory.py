import sys

from app.core import memory


def test_release_free_memory_never_raises_and_reports_a_bool():
    result = memory.release_free_memory()
    assert isinstance(result, bool)
    if not sys.platform.startswith("linux"):
        assert result is False  # glibc only; a harmless no-op elsewhere


def test_release_free_memory_is_a_no_op_without_glibc(monkeypatch):
    monkeypatch.setattr(memory, "_malloc_trim", None)
    assert memory.release_free_memory() is False
