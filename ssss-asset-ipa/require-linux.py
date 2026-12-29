"""Wait for the parallel Linux job of this exact workflow attempt; fail closed."""
import json,os,time,urllib.request
repo=os.environ["GITHUB_REPOSITORY"]
run=os.environ["GITHUB_RUN_ID"]
attempt=os.environ["GITHUB_RUN_ATTEMPT"]
url=f"https://api.github.com/repos/{repo}/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100"
req=urllib.request.Request(url,headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"})
deadline=time.monotonic()+600
while time.monotonic()<deadline:
    with urllib.request.urlopen(req,timeout=30) as response:
        jobs=json.load(response)["jobs"]
    matches=[j for j in jobs if j["name"]=="Linux import audit and portable host preflight"]
    if len(matches)>1:raise RuntimeError("Ambiguous Linux job")
    if matches:
        j=matches[0]
        print(f"Linux gate: {j['status']} / {j.get('conclusion')}",flush=True)
        if j["status"]=="completed":
            if j.get("conclusion")!="success":raise RuntimeError("Linux preflight did not pass")
            print("SSSS_LINUX_PREFLIGHT_APPROVED",flush=True)
            break
    else:print("Linux job not yet registered",flush=True)
    time.sleep(15)
else:raise RuntimeError("Linux preflight gate timed out; no IPA upload")
