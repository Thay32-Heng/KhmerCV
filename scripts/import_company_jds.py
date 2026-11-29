"""Publish extracted company listings to a running KhmerCV backend.

Reads the ``listings.json`` produced by ``extract_company_jds.py`` and POSTs each
row as a shared company listing (``source="company"``), which only an
administrator may create.

    # see what would be sent, send nothing
    python scripts/import_company_jds.py out/listings.json --dry-run

    # publish the entry-level roles only
    python scripts/import_company_jds.py out/listings.json --scope entry \
        --api http://127.0.0.1:8000 --email admin@example.com --apply

Credentials come from --email/--password or KHMERCV_ADMIN_EMAIL /
KHMERCV_ADMIN_PASSWORD. Re-running is safe: each listing carries a stable
client ID derived from its source file and title, so a retry returns the row
that already exists instead of duplicating it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

UNREVIEWED_TITLE = "Role to review"


def request(
    method: str, url: str, payload: dict[str, Any] | None = None, token: str = ""
) -> tuple[int, Any]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read().decode("utf-8")
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return error.code, parsed
    except urllib.error.URLError as error:
        return 0, {"error": {"code": "unreachable", "message": str(error.reason)}}


def client_id_for(listing: dict[str, Any]) -> str:
    key = f"{listing.get('source_file', '')}|{listing.get('company', '')}|{listing.get('title', '')}"
    return "co-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:18]


def to_payload(listing: dict[str, Any]) -> dict[str, Any]:
    return {
        "client_id": client_id_for(listing),
        "source": "company",
        "source_file": listing.get("source_file", ""),
        "title": listing.get("title", "").strip(),
        "company": listing.get("company", "").strip(),
        "headcount": None,
        "location": listing.get("location", ""),
        "work_type": listing.get("work_type", ""),
        "summary": listing.get("summary", ""),
        "level": listing.get("level", "unclassified"),
        # Imported descriptions are not requirements. They remain unscored
        # until a reviewer approves structured requirements in the app.
        "requirements": {
            "skills": [],
            "experience": [],
            "education": [],
            "languages": [],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("listings", type=Path)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--scope", choices=("entry", "all"), default="entry")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--email", default=os.environ.get("KHMERCV_ADMIN_EMAIL", ""))
    parser.add_argument(
        "--password", default=os.environ.get("KHMERCV_ADMIN_PASSWORD", "")
    )
    parser.add_argument("--include-unreviewed", action="store_true")
    parser.add_argument(
        "--apply", action="store_true", help="Actually publish (default is a dry run)"
    )
    parser.add_argument("--dry-run", action="store_true", help="Explicit no-op preview")
    args = parser.parse_args()

    rows = json.loads(args.listings.read_text(encoding="utf-8"))
    if args.scope == "entry":
        rows = [row for row in rows if row.get("level") == "entry"]
    if not args.include_unreviewed:
        rows = [row for row in rows if row.get("title") != UNREVIEWED_TITLE]
    rows = [row for row in rows if row.get("title") and row.get("company")]
    if args.limit:
        rows = rows[: args.limit]

    apply = args.apply and not args.dry_run
    print(f"{len(rows)} listing(s) selected (scope={args.scope})")
    if not apply:
        for row in rows:
            print(
                f"  would publish: {row['company']} — {row['title']} [{row.get('level', 'unclassified')}]"
            )
        print("\ndry run: nothing was sent. Add --apply to publish.")
        return

    if not args.email or not args.password:
        raise SystemExit(
            "Set --email/--password or KHMERCV_ADMIN_EMAIL/KHMERCV_ADMIN_PASSWORD."
        )

    status, body = request(
        "POST",
        f"{args.api}/api/auth/login",
        {"email": args.email, "password": args.password},
    )
    token = (body or {}).get("token", "") if isinstance(body, dict) else ""
    if status != 200 or not token:
        raise SystemExit(f"Login failed ({status}): {body}")
    user = (body or {}).get("user", {}) if isinstance(body, dict) else {}
    if user.get("role") != "admin":
        raise SystemExit(
            "The signed-in account is not an administrator; nothing was imported."
        )
    print("signed in as administrator")

    created = existing = failed = 0
    for row in rows:
        status, body = request("POST", f"{args.api}/api/jobs", to_payload(row), token)
        label = f"{row['company']} — {row['title']}"
        if status == 201:
            created += 1
            print(f"  ok      {label}")
        elif status == 200:
            existing += 1
            print(f"  exists  {label}")
        else:
            failed += 1
            print(f"  FAILED  {label}: {status} {body}")

    print(f"\npublished: {created} · already present: {existing} · failed: {failed}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
