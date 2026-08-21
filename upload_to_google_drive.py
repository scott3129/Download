#!/usr/bin/env python3
"""Upload the scraped AIA product folder to the user's Google Drive.

Beginner path: Google Cloud OAuth desktop client + browser login.
Advanced path: service account JSON shared to a Drive folder.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def drive_service_oauth(client_json: Path, token_json: Path):
    creds = None
    if token_json.exists():
        creds = Credentials.from_authorized_user_file(str(token_json), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        if not client_json.exists():
            raise FileNotFoundError(
                f"找不到 OAuth 檔案：{client_json}\n"
                "請先依 README 從 Google Cloud 下載 credentials.json"
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(client_json), SCOPES)
        creds = flow.run_local_server(port=0)
        token_json.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def drive_service_account(key_json: Path):
    creds = service_account.Credentials.from_service_account_file(
        str(key_json), scopes=SCOPES
    )
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def create_folder(service, name: str, parent_id: str | None) -> str:
    body = {"name": name, "mimeType": FOLDER_MIME}
    if parent_id:
        body["parents"] = [parent_id]
    folder = service.files().create(body=body, fields="id").execute()
    return folder["id"]


def upload_file(service, local: Path, parent_id: str) -> str:
    media = MediaFileUpload(str(local), resumable=True)
    body = {"name": local.name, "parents": [parent_id]}
    created = (
        service.files()
        .create(body=body, media_body=media, fields="id")
        .execute()
    )
    return created["id"]


def upload_tree(service, root: Path, parent_id: str | None) -> str:
    folder_ids = {root: create_folder(service, root.name, parent_id)}
    files = sorted(p for p in root.rglob("*") if p.is_file())
    for index, path in enumerate(files, start=1):
        parent_dir = path.parent
        if parent_dir not in folder_ids:
            # Create missing parent folders from the root down.
            missing = []
            cursor = parent_dir
            while cursor not in folder_ids:
                missing.append(cursor)
                cursor = cursor.parent
            for folder in reversed(missing):
                folder_ids[folder] = create_folder(
                    service, folder.name, folder_ids[folder.parent]
                )
        print(f"[{index}/{len(files)}] 上傳 {path.relative_to(root)}")
        upload_file(service, path, folder_ids[parent_dir])
    return folder_ids[root]


def main() -> int:
    load_env_file(Path(".env"))
    parser = argparse.ArgumentParser(description="把 output 資料夾上傳到 Google Drive")
    parser.add_argument("--source", default="output", help="要上傳的資料夾")
    parser.add_argument(
        "--folder-id",
        default=os.environ.get("GOOGLE_DRIVE_FOLDER_ID", ""),
        help="已有的 Google Drive 資料夾 ID（選填）",
    )
    parser.add_argument(
        "--client-json",
        default=os.environ.get("GOOGLE_OAUTH_CLIENT_JSON", "credentials.json"),
        help="OAuth credentials.json 路徑",
    )
    parser.add_argument(
        "--token-json",
        default="token.json",
        help="登入後會自動產生的 token 檔",
    )
    parser.add_argument(
        "--service-account",
        default=os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", ""),
        help="服務帳戶 JSON（進階，選填）",
    )
    args = parser.parse_args()

    source = Path(args.source)
    if not source.exists():
        print(f"找不到資料夾 {source}，請先執行：python scrape_aia.py", file=sys.stderr)
        return 1

    if args.service_account:
        service = drive_service_account(Path(args.service_account))
    else:
        service = drive_service_oauth(Path(args.client_json), Path(args.token_json))

    parent = args.folder_id or None
    folder_id = upload_tree(service, source, parent)
    print("上傳完成。")
    print(f"Drive 資料夾 ID：{folder_id}")
    print(f"開啟：https://drive.google.com/drive/folders/{folder_id}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    except json.JSONDecodeError as exc:
        print(f"Google 憑證 JSON 格式不正確：{exc}", file=sys.stderr)
        raise SystemExit(1)
