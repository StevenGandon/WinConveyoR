"""Files of the shared packages, in STORAGE_DIR."""
import hashlib
from pathlib import Path

from fastapi import HTTPException, UploadFile

from api.core.config import get_settings
from api.db.models.package import Package

_CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming chunks


def store_file(upload: UploadFile, stored_name: str) -> tuple[Path, str, int]:
    """Stream an upload to STORAGE_DIR, returning (path, sha256_hex, size)."""
    settings = get_settings()
    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    stored = settings.STORAGE_DIR / stored_name
    sha256 = hashlib.sha256()
    size = 0
    try:
        with stored.open("wb") as out:
            while chunk := upload.file.read(_CHUNK_SIZE):
                size += len(chunk)
                if size > settings.MAX_ARCHIVE_SIZE:
                    raise HTTPException(
                        status_code=413, detail=f"Archive larger than {settings.MAX_ARCHIVE_SIZE} bytes"
                    )
                sha256.update(chunk)
                out.write(chunk)
    except BaseException:
        stored.unlink(missing_ok=True)
        raise
    return stored, sha256.hexdigest(), size


def delete_files(pkg: Package) -> None:
    for path in (pkg.archive_path, pkg.config_path):
        Path(path).unlink(missing_ok=True)
