"""Retrieve only the small canonical-profile/icon workspace, not the RomFS or NSP."""
import json,os,sys
from pathlib import Path
from google.oauth2 import service_account
from googleapiclient.discovery import build
from prepare_actions import download_drive_file, extract_verified_archive
d=json.loads(Path(sys.argv[1]).read_text())
out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
assert d["title_id"]=="010052002750A000" and d["prepared"]["shader_chain"]=="0724088d3779"
auth=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
api=build("drive","v3",credentials=auth,cache_discovery=False)
archive=out/"workspace.tar.zst"
download_drive_file(api,d["work_archive"],archive)
extract_verified_archive(archive,out/"work")
archive.unlink()
