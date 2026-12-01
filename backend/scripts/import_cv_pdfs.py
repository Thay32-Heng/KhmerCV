"""Bulk-import volunteer CV PDFs from a folder tree into the KhmerCV database.

The tree is one folder per volunteer account, one PDF per candidate CV:

    drive-download-.../
      Rea Rithy - រៀ រិទ្ធី/      -> rithy@gmail.com
        CV_ON HUY.pdf             -> one draft CV owned by that account
      ...

Each file goes through the exact code path the website uses for a document
upload (``app.routers.cvs._create_imported_cv``): text extraction, one model
call, then a Draft CV where every field is marked for review. Nothing is
published and nothing is approved.

The original PDF is stored as the CV's private ``cv_source`` file, in the
database when ``KHMERCV_FILE_STORAGE=db`` (the default on Postgres).

Safety:
  * ``--dry-run`` is the default. Nothing is written without ``--apply``.
  * A PDF already imported **for the same account** is skipped, so a re-run
    never imports the same file twice. The same PDF under a different account
    is imported and flagged ``duplicate_other_owner`` in the report, because
    each folder's CVs belong to that folder's account. ``--force`` imports
    even a same-owner match.
  * One bad file never stops the batch: every failure is caught, reported and
    the run continues.
  * Every run writes a CSV report next to ``backend/data``.

Usage (from ``backend/``):

    .venv/bin/python scripts/import_cv_pdfs.py --dry-run
    .venv/bin/python scripts/import_cv_pdfs.py --apply --limit 3
    .venv/bin/python scripts/import_cv_pdfs.py --apply
    .venv/bin/python scripts/import_cv_pdfs.py --verify

``--limit`` counts files actually imported (or that would be, in a dry run), so
small batches are usable for resuming.

The AI provider must be configured (``KHMERCV_AI_PROVIDER``, ``_API_KEY``,
``_MODEL``) or every import fails with ``provider_not_configured``. Use
``--env-file`` to load those values from a file instead of the shell.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import os
import sys
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_SOURCE = Path(
    "/home/romeo/Projects/PPNJ-CV/Job Description/Test/"
    "drive-download-20261130T173134Z-1-001"
)


def folder_key(name: str) -> str:
    """Compare folder names without the zero-width spaces Drive adds."""
    return name.replace("\u200b", "").strip()


# Folder name -> account email. Every folder below has a matching active
# account. A folder that is missing here is reported and skipped, never
# guessed. Keys are compared through folder_key().
FOLDER_OWNERS: dict[str, str] = {
    "Chan Soriya ចាន់សូរិយា": "soriya@gmail.com",
    "Hout Sokleng": "sokleng@gmail.com",
    "Luom Thavanchai": "thavanchai@gmail.com",
    "Phrak Ousa": "ousa@gmail.com",
    "Pring Sovannnvatey": "vatey@gmail.com",
    "Rea Rithy - រៀ រិទ្ធី": "rithy@gmail.com",
    "SIM SREYPY": "py@gmail.com",
    "Thai Komphaknika": "nika@gmail.com",
    "Thai Thona": "thona@gmail.com",
    "Vuthy Chantha": "votha@gmail.com",
    "Yoeurng Ratha": "rotha@gmail.com",
    "ក្រៀម ចាន់ធា I KREAM CHANTHEA": "chanthea@gmail.com",
}

# Romeo's own batch is deliberately excluded (132 files, not 139).
SKIP_FOLDER_PREFIXES = ("Heng Sengthay",)

# Provider failures worth another attempt. Everything else is final.
TRANSIENT_CODES = (
    "provider_http_429",
    "provider_http_500",
    "provider_http_502",
    "provider_http_503",
    "provider_http_504",
    "provider_timeout",
    "provider_unreachable",
    "provider_rate_limited",
)

COLUMNS = [
    "folder",
    "file",
    "bytes",
    "sha256",
    "owner_email",
    "status",
    "cv_id",
    "name_en",
    "scanned",
    "seconds",
    "note",
    "error",
]


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ before the app config is imported."""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key:
            os.environ[key] = value.strip().strip('"').strip("'")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--env-file", type=Path, default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Write to the database. Without it the run is a dry run.",
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview only (the default).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Import at most N files. Already-imported files do not count.",
    )
    parser.add_argument(
        "--folder", default="", help="Only folders whose name contains this text."
    )
    parser.add_argument(
        "--file", default="", help="Only files whose name contains this text."
    )
    parser.add_argument("--template", default="modern")
    parser.add_argument(
        "--max-mb",
        type=float,
        default=20.0,
        help="Largest PDF accepted for this run (the API cap is 10 MB).",
    )
    parser.add_argument(
        "--no-pdftotext",
        action="store_true",
        help="Do not fall back to poppler when a PDF cannot be decoded in-process.",
    )
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--sleep", type=float, default=0.5)
    parser.add_argument("--force", action="store_true", help="Ignore the SHA-256 skip.")
    parser.add_argument(
        "--strict-folders",
        action="store_true",
        help="Abort when a folder has no account mapping instead of skipping it.",
    )
    parser.add_argument("--verify", action="store_true", help="Report and exit.")
    parser.add_argument("--report", type=Path, default=None)
    return parser.parse_args()


def collect_files(args: argparse.Namespace) -> list[tuple[str, Path]]:
    if not args.source.is_dir():
        raise SystemExit(f"Source folder not found: {args.source}")

    found: list[tuple[str, Path]] = []
    unknown: list[str] = []
    seen_folders: set[str] = set()
    for folder in sorted(os.listdir(args.source)):
        path = args.source / folder
        if not path.is_dir():
            continue
        if any(folder.startswith(prefix) for prefix in SKIP_FOLDER_PREFIXES):
            continue
        key = folder_key(folder)
        if key not in FOLDER_OWNERS:
            unknown.append(folder)
            continue
        seen_folders.add(key)
        if args.folder and args.folder.lower() not in folder.lower():
            continue
        for name in sorted(os.listdir(path)):
            if not name.lower().endswith(".pdf"):
                continue
            if args.file and args.file.lower() not in name.lower():
                continue
            found.append((folder, path / name))

    if unknown:
        message = "Folders with no account mapping:\n  " + "\n  ".join(unknown)
        if args.strict_folders:
            raise SystemExit(f"{message}\nAdd them to FOLDER_OWNERS before importing.")
        print(f"WARNING: {message}\n  -> skipped")

    missing = [folder for folder in FOLDER_OWNERS if folder not in seen_folders]
    if missing:
        print("WARNING: mapped folders not present on disk:\n  " + "\n  ".join(missing))

    return found


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pdftotext_extract(data: bytes) -> str:
    """Read a PDF's text with poppler, used only when the in-process reader fails."""
    import os
    import subprocess
    import tempfile

    # delete=False: Windows cannot reopen a NamedTemporaryFile that is still open
    # by the parent, which made the child read an empty file.
    handle = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    try:
        handle.write(data)
        handle.flush()
        handle.close()
        try:
            result = subprocess.run(
                ["pdftotext", "-layout", "-enc", "UTF-8", handle.name, "-"],
                capture_output=True,
                check=False,
                timeout=120,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
    finally:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
    if result.returncode != 0:
        return ""
    return result.stdout.decode("utf-8", "replace")


# The app refuses a Khmer PDF's broken text layer on purpose (it renders the
# pages for Vision instead). Only a reader *failure* may be recovered here.
_UNREADABLE = "could not be read"


def install_pdftotext_fallback() -> bool:
    """Let a PDF whose text the in-process reader cannot decode still import.

    A few Canva exports defeat pypdf's text extraction but read correctly with
    poppler. ``pdftotext`` is only consulted after the normal path raises, so
    files that already work are untouched. Returns False when poppler is absent.
    """
    import shutil

    from app import cv_file_import
    from app.cv_file_import import MAX_CV_TEXT_CHARS, CVFileRejected, ExtractedDocument
    from app.routers import cvs as cvs_router

    if shutil.which("pdftotext") is None:
        return False

    original = cvs_router.extract_cv_file_document

    def with_fallback(filename: str | None, data: bytes) -> ExtractedDocument:
        try:
            return original(filename, data)
        except CVFileRejected as rejected:
            if not data.startswith(b"%PDF-") or _UNREADABLE not in str(rejected):
                raise
            text = pdftotext_extract(data)
            cleaned = "\n".join(
                line.strip() for line in text.splitlines() if line.strip()
            )
            if not cleaned:
                raise
            if len(cleaned) > MAX_CV_TEXT_CHARS:
                raise CVFileRejected(
                    "This CV contains more than 12,000 characters. "
                    "Shorten it before importing."
                ) from rejected
            # No page images are available from a text-only read, so a certificate
            # scan on an image-only page is not picked up in this path.
            return ExtractedDocument(
                text=cv_file_import._normalize_khmer_pdf_text(cleaned)
            )

    cvs_router.extract_cv_file_document = with_fallback
    return True


def report_path(args: argparse.Namespace) -> Path:
    if args.report:
        return args.report
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return BACKEND_DIR / "data" / f"cv-import-{stamp}.csv"


class FileRecord:
    """One CSV row, written once the file's outcome is known."""

    def __init__(
        self, writer: Any, handle: Any, folder: str, path: Path, email: str
    ) -> None:
        self._writer = writer
        self._handle = handle
        self.row: dict[str, Any] = {
            "folder": folder,
            "file": path.name,
            "owner_email": email,
        }
        self._started = time.monotonic()
        self._done = False

    def finish(self, status: str, **extra: Any) -> None:
        # One row per file: an exception raised after the row was written (a
        # closed stdout, a flush error) must not add a second "error" row.
        if self._done:
            return
        self._done = True
        self.row["status"] = status
        self.row["seconds"] = round(time.monotonic() - self._started, 1)
        self.row.update(extra)
        self._writer.writerow([self.row.get(column, "") for column in COLUMNS])
        self._handle.flush()


def safe_rollback(session: Any) -> None:
    # A dead Neon connection must not end the batch, so the rollback is best
    # effort: the next file opens a fresh session anyway.
    with suppress(Exception):
        session.rollback()


def find_imported(session: Any, digest: str, owner_id: str) -> str | None:
    """The CV id of this PDF when it already belongs to this account."""
    from sqlalchemy import select

    from app.models import CV, FileAsset

    return session.scalar(
        select(FileAsset.cv_id)
        .join(CV, CV.id == FileAsset.cv_id)
        .where(
            FileAsset.sha256 == digest,
            FileAsset.kind == "cv_source",
            CV.owner_id == owner_id,
        )
    )


def find_other_owner_copy(session: Any, digest: str, owner_id: str) -> str | None:
    """The CV id of the same PDF under a different account, if any.

    Ownerless CVs (``owner_id IS NULL``) count as another account: SQL ``!=``
    would silently drop them.
    """
    from sqlalchemy import or_, select

    from app.models import CV, FileAsset

    return session.scalar(
        select(FileAsset.cv_id)
        .join(CV, CV.id == FileAsset.cv_id)
        .where(
            FileAsset.sha256 == digest,
            FileAsset.kind == "cv_source",
            or_(CV.owner_id.is_(None), CV.owner_id != owner_id),
        )
        .limit(1)
    )


def is_transient(code: str) -> bool:
    return any(code.startswith(prefix) for prefix in TRANSIENT_CODES)


async def import_one(
    session: Any,
    path: Path,
    data: bytes,
    template: str,
    owner_id: str,
    digest: str,
    retries: int,
    known_before: str | None = None,
) -> tuple[tuple[str, str, int | None] | None, str]:
    """Import one document with retries.

    Returns ``((cv_id, name_en, scanned), "")`` on success, or
    ``(None, error_code)`` on failure. A commit that succeeded before an
    exception is detected and reported as success, so a retry cannot leave a
    second copy behind. ``known_before`` is the CV that already held this PDF
    before the attempt, so a pre-existing copy is never mistaken for a fresh
    one (relevant under ``--force``).
    """
    from sqlalchemy import func, select

    from app.cv_file_import import CVFileRejected
    from app.errors import ApiError
    from app.models import CV, FileAsset
    from app.routers.cvs import _create_imported_cv

    def describe(cv_id: str) -> tuple[str, str, int | None]:
        """Name and certificate count of a committed CV, best effort.

        A metadata query failing must not turn an import that did commit into
        a reported failure, so unknown values stay ``""``/``None``.
        """
        try:
            name = session.scalar(select(CV.name_en).where(CV.id == cv_id)) or ""
            scanned = session.scalar(
                select(func.count())
                .select_from(FileAsset)
                .where(FileAsset.cv_id == cv_id, FileAsset.kind == "certificate")
            )
        except Exception:  # noqa: BLE001 - reporting only
            return (cv_id, "", None)
        return (cv_id, name, int(scanned or 0))

    error = ""
    for attempt in range(retries + 1):
        try:
            result = await _create_imported_cv(
                session,
                path.name,
                data,
                template,
                owner_id=owner_id,
            )
            return (
                (result.cv.id, result.cv.name_en or "", result.scanned_certificates),
                "",
            )
        except ApiError as exc:
            error = exc.code or str(exc)
            safe_rollback(session)
            if not is_transient(error):
                return None, error
        except CVFileRejected as exc:
            safe_rollback(session)
            return None, str(exc)
        except Exception as exc:  # noqa: BLE001 - keep the batch going
            safe_rollback(session)
            committed = find_imported(session, digest, owner_id)
            if committed and committed != known_before:
                return describe(committed), ""
            error = f"{type(exc).__name__}: {exc}"
        if attempt < retries:
            await asyncio.sleep(2 * (attempt + 1))
    return None, error


def verify() -> int:
    from sqlalchemy import func, select

    from app.db import SessionLocal
    from app.models import CV, User

    with SessionLocal() as session:
        rows = session.execute(
            select(User.email, func.count(CV.id))
            .join(CV, CV.owner_id == User.id)
            .group_by(User.email)
            .order_by(func.count(CV.id).desc())
        ).all()
        total = session.scalar(select(func.count()).select_from(CV)) or 0
        unnamed = (
            session.scalar(select(func.count()).select_from(CV).where(CV.name_en == ""))
            or 0
        )

    print(f"{'account':32} {'CVs':>5}")
    for email, count in rows:
        print(f"{email:32} {count:>5}")
    print(f"{'TOTAL':32} {total:>5}")
    print(f"CVs with an empty English name: {unnamed}")
    return 0


async def run(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from app import cv_file_import
    from app.ai.provider import NoopTranslator, build_translator
    from app.config import settings
    from app.db import SessionLocal
    from app.models import User

    if not args.no_pdftotext and install_pdftotext_fallback():
        print("PDF text fallback: poppler pdftotext enabled")

    provider = build_translator(settings)
    if isinstance(provider, NoopTranslator):
        message = (
            "The AI provider is not configured "
            f"({provider.code}). Set KHMERCV_AI_PROVIDER, KHMERCV_AI_API_KEY and "
            "KHMERCV_AI_MODEL, or pass --env-file with those values."
        )
        if args.apply:
            raise SystemExit(message)
        print(f"WARNING: {message}")

    print(
        f"{'APPLY' if args.apply else 'DRY RUN'} · provider={settings.ai_provider}/{settings.ai_model}"
    )
    print(f"database={settings.database_url.split('@')[-1]}")
    print(f"file storage={settings.file_storage}")

    cv_file_import.MAX_CV_FILE_BYTES = int(args.max_mb * 1024 * 1024)

    files = collect_files(args)
    if not files:
        print("No matching PDFs.")
        return 1

    out = report_path(args)
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = {"imported": 0, "skipped": 0, "failed": 0, "too_large": 0}
    unnamed: list[str] = []
    cross_owner: list[str] = []
    started = time.monotonic()
    attempts = 0

    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        handle.flush()

        for index, (folder, path) in enumerate(files, start=1):
            tag = f"[{index}/{len(files)}] {folder.strip()}/{path.name}"
            email = FOLDER_OWNERS[folder_key(folder)]
            record = FileRecord(writer, handle, folder.strip(), path, email)
            row = record.row
            finish = record.finish

            try:
                row["bytes"] = path.stat().st_size
                if row["bytes"] > args.max_mb * 1024 * 1024:
                    counts["too_large"] += 1
                    finish("too_large", error=f"{row['bytes'] / 1e6:.1f} MB")
                    print(f"{tag} -> SKIP too large ({row['bytes'] / 1e6:.1f} MB)")
                    continue
                row["sha256"] = sha256_of(path)

                with SessionLocal() as session:
                    owner = session.scalar(select(User).where(User.email == email))
                    if owner is None or not owner.is_active:
                        counts["failed"] += 1
                        finish("owner_missing", error=f"no active account {email}")
                        print(f"{tag} -> FAILED no active account {email}")
                        continue

                    existing_before = find_imported(session, row["sha256"], owner.id)
                    already = None if args.force else existing_before
                    if already:
                        counts["skipped"] += 1
                        finish("already_imported", cv_id=already)
                        print(f"{tag} -> already imported ({already})")
                        continue

                    other = find_other_owner_copy(session, row["sha256"], owner.id)
                    if other:
                        cross_owner.append(
                            f"{folder.strip()}/{path.name} (also {other})"
                        )

                    if not args.apply:
                        counts["imported"] += 1
                        attempts += 1
                        finish(
                            "would_import",
                            note=f"duplicate of {other}" if other else "",
                        )
                        print(
                            f"{tag} -> would import for {email}"
                            + (f" (same PDF as {other})" if other else "")
                        )
                        if args.limit and attempts >= args.limit:
                            print(f"Reached --limit {args.limit}.")
                            break
                        continue

                    data = path.read_bytes()
                    outcome, error = await import_one(
                        session,
                        path,
                        data,
                        args.template,
                        owner.id,
                        row["sha256"],
                        args.retries,
                        known_before=existing_before,
                    )
                    if outcome is None:
                        counts["failed"] += 1
                        finish("failed", error=error)
                        print(f"{tag} -> FAILED {error}")
                        continue

                    cv_id, name, scanned = outcome
                    counts["imported"] += 1
                    attempts += 1
                    finish(
                        "imported",
                        cv_id=cv_id,
                        name_en=name,
                        scanned="" if scanned is None else scanned,
                        note=f"duplicate of {other}" if other else "",
                    )
                    if not name and scanned is not None:
                        unnamed.append(f"{folder.strip()}/{path.name}")
                    shown = "?" if scanned is None else scanned
                    print(f"{tag} -> {cv_id} name={name or '(empty)'} scans={shown}")
                    if args.limit and attempts >= args.limit:
                        print(f"Reached --limit {args.limit}.")
                        break
                    if args.sleep:
                        await asyncio.sleep(args.sleep)
            except Exception as exc:  # noqa: BLE001 - one bad file must not stop the batch
                counts["failed"] += 1
                finish("error", error=f"{type(exc).__name__}: {exc}")
                print(f"{tag} -> ERROR {type(exc).__name__}: {exc}")

    elapsed = time.monotonic() - started
    verb = "imported" if args.apply else "would import"
    print()
    print(
        f"{verb}={counts['imported']} skipped={counts['skipped']} "
        f"failed={counts['failed']} too_large={counts['too_large']}"
    )
    print(f"elapsed={elapsed / 60:.1f} min · report={out}")
    if cross_owner:
        print(f"Same PDF already owned by another account ({len(cross_owner)}):")
        for item in cross_owner:
            print(f"  {item}")
    if unnamed:
        print(f"CVs with an empty name ({len(unnamed)}):")
        for item in unnamed:
            print(f"  {item}")
    return 0


def main() -> int:
    args = parse_args()
    if args.env_file:
        if not args.env_file.is_file():
            raise SystemExit(f"Env file not found: {args.env_file}")
        load_env_file(args.env_file)
    if args.verify:
        return verify()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
