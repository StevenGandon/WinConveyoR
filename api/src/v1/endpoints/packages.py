import hashlib
import json
import re
import uuid
from pathlib import Path

import yaml
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from api.core.rate_limiter import limiter
from api.db.models.package import Package
from api.db.models.user import User
from api.schemas.package import PackageOut
from api.src.v1.deps import get_current_user, get_db
from api.src.v1.storage import delete_files, store_file

router = APIRouter()

_MAX_CONFIG_SIZE = 1024 * 1024
_ARCHIVE_SUFFIXES = (".zip", ".tar.gz", ".tgz")
_JSON_SUFFIXES = (".json",)          # built package config
_YAML_SUFFIXES = (".yml", ".yaml")   # unbuilt package config


# they end up in file names and in the arguments of the client
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
# field: size of its column
_IDENTIFIERS = {"name": 100, "version": 50, "arch": 50, "machine": 50}
_MAX_FILENAME = 255


def _package_or_404(db: Session, package_id: int) -> Package:
    pkg = db.get(Package, package_id)
    if pkg is None:
        raise HTTPException(status_code=404, detail="Package not found")
    return pkg


def _kind_from_config(filename: str) -> str:
    lowered = filename.lower()
    if lowered.endswith(_JSON_SUFFIXES):
        return "built"
    if lowered.endswith(_YAML_SUFFIXES):
        return "unbuilt"
    raise HTTPException(
        status_code=400,
        detail="Config must be package.json (built) or package.yml (unbuilt)",
    )


def _require(data: dict, key: str, source: str):
    if key not in data or data[key] in (None, ""):
        raise HTTPException(status_code=400, detail=f"Missing '{key}' in {source}")
    return data[key]


def _check_meta(meta: dict) -> dict:
    """The config is written by the user: only what the list and the client can read back is stored."""
    for field, size in _IDENTIFIERS.items():
        # YAML reads `version: 1.0` as a number
        value = str(meta[field]) if type(meta[field]) in (int, float) else meta[field]
        if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) or len(value) > size:
            raise HTTPException(status_code=400, detail=f"Invalid {field} in the config")
        meta[field] = value
    if meta["description"] is not None and not isinstance(meta["description"], str):
        raise HTTPException(status_code=400, detail="Invalid description in the config, expected a text")
    depends = meta["depends"] or []
    if not isinstance(depends, list) or not all(isinstance(dep, str) for dep in depends):
        raise HTTPException(status_code=400, detail="Invalid dependencies in the config, expected a list of names")
    meta["depends"] = depends
    return meta


def _parse_config(kind: str, raw: bytes) -> dict:
    """Extract package metadata from the uploaded config (json or yaml)."""
    if kind == "built":
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as e:
            raise HTTPException(status_code=400, detail=f"Invalid package.json: {e}") from e
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="package.json must be an object")
        return {
            "name": _require(data, "package", "package.json"),
            "version": _require(data, "version", "package.json"),
            "arch": _require(data, "architecture", "package.json"),
            "machine": _require(data, "machine", "package.json"),
            "description": data.get("description"),
            "depends": data.get("depends"),
        }

    # unbuilt -> yaml wizard config
    try:
        data = yaml.safe_load(raw)
    except (yaml.YAMLError, ValueError, RecursionError) as e:
        raise HTTPException(status_code=400, detail=f"Invalid package.yml: {e}") from e
    if not isinstance(data, dict) or "wizard" not in data:
        raise HTTPException(status_code=400, detail="package.yml must contain a 'wizard' section")
    meta = data["wizard"].get("metadata") if isinstance(data["wizard"], dict) else None
    if not isinstance(meta, dict):
        raise HTTPException(status_code=400, detail="Missing 'wizard.metadata' in package.yml")
    return {
        "name": _require(meta, "name", "package.yml metadata"),
        "version": _require(meta, "version", "package.yml metadata"),
        "arch": _require(meta, "architecture", "package.yml metadata"),
        "machine": _require(meta, "machine", "package.yml metadata"),
        "description": meta.get("description"),
        "depends": meta.get("deps"),
    }


def _archive_response(pkg: Package) -> FileResponse:
    if not Path(pkg.archive_path).is_file():
        raise HTTPException(status_code=410, detail="Artifact no longer available")
    return FileResponse(
        pkg.archive_path,
        filename=pkg.archive_filename,
        media_type="application/octet-stream",
    )


@router.post("", response_model=PackageOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def upload_package(
    request: Request,
    archive: UploadFile = File(...),
    config: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not (archive.filename or "").lower().endswith(_ARCHIVE_SUFFIXES):
        allowed = ", ".join(_ARCHIVE_SUFFIXES)
        raise HTTPException(status_code=400, detail=f"Archive must be one of: {allowed}")

    archive_name = Path(archive.filename or "archive").name
    config_name = Path(config.filename or "config").name
    if max(len(archive_name), len(config_name)) > _MAX_FILENAME:
        raise HTTPException(status_code=400, detail="File name too long")

    kind = _kind_from_config(config_name)
    content = config.file.read(_MAX_CONFIG_SIZE + 1)
    if len(content) > _MAX_CONFIG_SIZE:
        raise HTTPException(status_code=413, detail="Config too large")
    meta = _check_meta(_parse_config(kind, content))
    config.file.seek(0)

    # the names of the user stay in the database, never on the disk
    prefix = uuid.uuid4().hex
    archive_path, checksum, size = store_file(archive, f"{prefix}.archive")
    if size == 0:
        archive_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Empty archive")
    config_path, _, _ = store_file(config, f"{prefix}.config")

    pkg = Package(
        name=meta["name"],
        version=meta["version"],
        description=meta["description"],
        arch=meta["arch"],
        machine=meta["machine"],
        depends=meta["depends"],
        kind=kind,
        owner_id=current_user.id,
        archive_filename=archive_name,
        archive_path=str(archive_path),
        config_filename=config_name,
        config_path=str(config_path),
        checksum=checksum,
        size=size,
    )
    db.add(pkg)
    db.commit()
    db.refresh(pkg)
    return pkg


@router.get("", response_model=list[PackageOut])
@limiter.limit("60/minute")
def list_packages(
    request: Request,
    q: str | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(Package)
    if q:
        term = f"%{q}%"
        query = query.filter(
            Package.name.ilike(term) | Package.description.ilike(term)
        )
    return query.order_by(Package.created_at.desc()).all()


@router.get("/{package_id}", response_model=PackageOut)
@limiter.limit("60/minute")
def get_package(request: Request, package_id: int, db: Session = Depends(get_db)):
    return _package_or_404(db, package_id)


@router.get("/{package_id}/download")
@limiter.limit("60/minute")
def download_package(request: Request, package_id: int, db: Session = Depends(get_db)):
    return _archive_response(_package_or_404(db, package_id))


# ── The package as a source of its own: wcr install <name> --source=<hub>/packages/<id>/source ──

def _built_or_404(db: Session, package_id: int) -> Package:
    pkg = _package_or_404(db, package_id)
    if pkg.kind != "built":
        raise HTTPException(status_code=404, detail="Only built packages can be installed")
    return pkg


def _archive_name(pkg: Package) -> str:
    suffix = next(s for s in _ARCHIVE_SUFFIXES if pkg.archive_filename.lower().endswith(s))
    return f"{pkg.name}_{pkg.checksum}{suffix}"


def _source_register(pkg: Package) -> str:
    return (f"Architecture: {pkg.arch}\nVersion: {pkg.version}\nMachine: {pkg.machine}\n"
            f"Location: /pkgs/{pkg.name}.json\n")


def _source_listing(pkg: Package) -> str:
    register_hash = hashlib.sha256(_source_register(pkg).encode()).hexdigest()
    return f"{pkg.name},{pkg.version},/register/{pkg.name}.list,{register_hash}"


@router.get("/{package_id}/source/pkgs.list", response_class=PlainTextResponse)
def source_listing(package_id: int, db: Session = Depends(get_db)):
    return _source_listing(_built_or_404(db, package_id))


@router.get("/{package_id}/source/checksum.hsh", response_class=PlainTextResponse)
def source_checksum(package_id: int, db: Session = Depends(get_db)):
    return hashlib.sha256(_source_listing(_built_or_404(db, package_id)).encode()).hexdigest()


@router.get("/{package_id}/source/register/{name}.list", response_class=PlainTextResponse)
def source_register(package_id: int, name: str, db: Session = Depends(get_db)):
    return _source_register(_built_or_404(db, package_id))


@router.get("/{package_id}/source/pkgs/{filename}")
def source_file(package_id: int, filename: str, db: Session = Depends(get_db)):
    pkg = _built_or_404(db, package_id)
    if filename == f"{pkg.name}.json":
        return {
            "package": pkg.name,
            "version": pkg.version,
            "architecture": pkg.arch,
            "machine": pkg.machine,
            "depends": pkg.depends,
            "description": pkg.description or "",
            "address": f"/pkgs/{_archive_name(pkg)}",
            "SHA256": pkg.checksum,
            "size": pkg.size,
        }
    if filename != _archive_name(pkg):
        raise HTTPException(status_code=404, detail="File not found")
    return _archive_response(pkg)


@router.delete("/{package_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("20/minute")
def delete_package(
    request: Request,
    package_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pkg = _package_or_404(db, package_id)
    if pkg.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not the package owner")
    db.delete(pkg)
    db.commit()
    delete_files(pkg)
