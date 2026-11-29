#!/usr/bin/env python3
"""Fetch a private game file from Drive using the Actions service account."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path


def fail(message: str) -> None:
    raise SystemExit(f"[XOWUE2iOS Drive] ERROR: {message}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", args.file_id):
        fail("Drive file ID has an invalid format")

    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    if not raw:
        fail("Actions secret GOOGLE_SERVICE_ACCOUNT_JSON is missing")
    try:
        info = json.loads(raw)
    except json.JSONDecodeError as error:
        fail(f"service-account JSON is invalid: {error}")

    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload

    credentials = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive.readonly"]
    )
    api = build("drive", "v3", credentials=credentials, cache_discovery=False)

    try:
        metadata = api.files().get(
            fileId=args.file_id, fields="id,name,mimeType,size"
        ).execute(num_retries=3)
    except Exception as error:
        fail(f"cannot read Drive metadata for the configured XEX: {error}")

    if metadata.get("name") != "default.xex":
        fail(f"expected default.xex, found {metadata.get('name')!r}")
    if metadata.get("mimeType") != "application/octet-stream":
        fail(f"unexpected Drive MIME type: {metadata.get('mimeType')!r}")
    if str(metadata.get("size", "")) != "23052288":
        fail(f"unexpected XEX size in Drive metadata: {metadata.get('size')!r}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        request = api.files().get_media(fileId=args.file_id)
        with args.output.open("wb") as output:
            downloader = MediaIoBaseDownload(output, request, chunksize=8 * 1024 * 1024)
            done = False
            while not done:
                status, done = downloader.next_chunk(num_retries=3)
                if status is not None:
                    print(f"Drive download: {status.progress():.0%}", flush=True)
        if args.output.stat().st_size != 23052288:
            fail(f"download size mismatch: {args.output.stat().st_size} bytes")
    except Exception as error:
        args.output.unlink(missing_ok=True)
        fail(f"Drive download failed: {error}")

    print(f"Downloaded private default.xex ({args.output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
