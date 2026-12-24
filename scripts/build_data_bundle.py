#!/usr/bin/env python3
"""Build pseuda-data.zip and pseuda-data.zip.sha256 from the data/ directory."""

from pathlib import Path
import hashlib
import shutil
import zipfile


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
VERSION = "1.2.0"
ARCHIVE_ROOT = "pseuda-data"
ZIP_PATH = ROOT / "pseuda-data.zip"
SHA256_PATH = ROOT / "pseuda-data.zip.sha256"
FIXED_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def main():
    if not DATA_DIR.is_dir():
        raise SystemExit(f"Data directory not found: {DATA_DIR}")

    version_file = DATA_DIR / "DATA_VERSION"
    if not version_file.is_file():
        raise SystemExit(f"Missing version file: {version_file}")
    actual_version = version_file.read_text(encoding="utf-8").strip()
    if actual_version.lower().startswith("v"):
        actual_version = actual_version[1:]
    if actual_version != VERSION:
        raise SystemExit(
            f"DATA_VERSION is '{actual_version}', expected '{VERSION}'. "
            "Update DATA_VERSION before building the bundle."
        )

    files = sorted(
        path
        for path in DATA_DIR.rglob("*")
        if path.is_file()
        and (
            path.name == "DATA_VERSION"
            or path.suffix in {".gz", ".json"}
        )
    )
    if not files:
        raise SystemExit(f"No files found in {DATA_DIR}")

    temporary_zip = ZIP_PATH.with_name(ZIP_PATH.name + ".tmp")
    with zipfile.ZipFile(
        temporary_zip,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as archive:
        for path in files:
            archive_name = str(Path(ARCHIVE_ROOT) / path.relative_to(DATA_DIR))
            info = zipfile.ZipInfo(archive_name, date_time=FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            with path.open("rb") as source, archive.open(info, "w") as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)
    temporary_zip.replace(ZIP_PATH)

    digest = hashlib.sha256()
    with ZIP_PATH.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)

    temporary_sha = SHA256_PATH.with_name(SHA256_PATH.name + ".tmp")
    temporary_sha.write_text(
        f"{digest.hexdigest()}  {ZIP_PATH.name}\n",
        encoding="utf-8",
    )
    temporary_sha.replace(SHA256_PATH)

    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"PSEUDA data bundle v{VERSION}")
    print(f"Files archived: {len(files)}")
    print(f"Zip: {ZIP_PATH} ({size_mb:.1f} MB)")
    print(f"SHA256: {SHA256_PATH}")
    print(f"{digest.hexdigest()}  {ZIP_PATH.name}")


if __name__ == "__main__":
    main()
