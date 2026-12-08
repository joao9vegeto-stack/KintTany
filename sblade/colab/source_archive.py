from __future__ import annotations
GAME_FOLDER_ID = "1PXUIOl6kZP2WN9H61zz_rLRt_TSiLN1m"
def list_children(api, folder):
    items, token = [], None
    while True:
        page = api.files().list(q=f"'{folder}' in parents and trashed = false",
            pageSize=1000, pageToken=token, fields="nextPageToken,files(id,name,mimeType,size,md5Checksum,appProperties)",
            supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        items.extend(page.get("files", []))
        token = page.get("nextPageToken")
        if not token: return items
