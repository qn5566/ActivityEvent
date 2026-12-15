"""Publish translation outputs only when their contents change."""

import os
import stat
import tempfile
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def staged_output(path):
    """Finish a new file beside the target before replacing the old version."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    os.close(fd)
    try:
        yield temporary
        temporary.chmod(mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_text_if_changed(path, text):
    """Keep existing bytes and timestamps when no update is needed."""
    path = Path(path)
    payload = text.encode("utf-8")
    if path.exists() and path.read_bytes() == payload:
        return False
    with staged_output(path) as temporary:
        temporary.write_bytes(payload)
    return True


def write_zip_if_changed(path, sources):
    """Compare uncompressed members, then stage and validate a changed ZIP."""
    path = Path(path)
    sources = [Path(source) for source in sources]
    expected_names = [source.name for source in sources]
    if path.exists():
        try:
            with zipfile.ZipFile(path) as archive:
                if archive.namelist() == expected_names and all(
                    archive.read(source.name) == source.read_bytes() for source in sources
                ):
                    return False
        except (zipfile.BadZipFile, EOFError, zlib.error):
            pass  # Rebuild a damaged previous output.
    with staged_output(path) as temporary:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for source in sources:
                archive.write(source, arcname=source.name)
        with zipfile.ZipFile(temporary) as archive:
            damaged = archive.testzip()
            if damaged is not None:
                raise zipfile.BadZipFile(f"Invalid ZIP member: {damaged}")
    return True
