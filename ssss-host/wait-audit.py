#!/usr/bin/env python3
import json,os,time,urllib.request
url=f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}/jobs?per_page=100"
headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
start=time.monotonic()
while time.monotonic()-start<1800:
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=30) as r:jobs=json.load(r)["jobs"]
        job=next((j for j in jobs if j["name"]=="Linux import audit and portable host preflight"),None)
        if job:
            print("Linux validation:",job["status"],job.get("conclusion"),flush=True)
            if job["status"]=="completed":
                if job["conclusion"]!="success":raise SystemExit("Linux ABI validation failed; refusing to publish IPA")
                raise SystemExit(0)
    except (OSError,ValueError) as exc:print("Preflight query retry:",type(exc).__name__,flush=True)
    time.sleep(15)
raise SystemExit("Linux preflight did not finish; IPA not published")
