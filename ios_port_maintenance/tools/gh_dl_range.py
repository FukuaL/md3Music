#!/usr/bin/env python3
"""Download latest workflow artifact with Range resume + retries."""
import json
import os
import sys
import time
import urllib.request

TOKEN = os.environ["GH_TOKEN"]
REPO = "FukuaL/md3music-ios-build"
API = "https://api.github.com"
OUT = sys.argv[1]


def api(path):
    r = urllib.request.Request(API + path)
    r.add_header("Authorization", "token " + TOKEN)
    r.add_header("Accept", "application/vnd.github+json")
    with urllib.request.urlopen(r, timeout=60) as x:
        return json.loads(x.read())


run = api(f"/repos/{REPO}/actions/workflows/ios-unsigned.yml/runs?per_page=1")["workflow_runs"][0]
arts = api(f"/repos/{REPO}/actions/runs/{run['id']}/artifacts")["artifacts"]
a = [x for x in arts if "ipa" in x["name"].lower() or "unsigned" in x["name"].lower()][0]
print("RUN", run["id"], "ARTIFACT", a["name"], "size", a["size_in_bytes"], flush=True)

# 拿 302 Location（不带 auth 跟随）
r = urllib.request.Request(f"{API}/repos/{REPO}/actions/artifacts/{a['id']}/zip")
r.add_header("Authorization", "token " + TOKEN)
r.add_header("Accept", "application/vnd.github+json")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

try:
    urllib.request.build_opener(NoRedirect).open(r, timeout=60)
except urllib.error.HTTPError as e:
    if e.code != 302:
        raise
    url = e.headers["Location"]

os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
part = OUT + ".part"
total = a["size_in_bytes"]
for attempt in range(1, 16):
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have >= total:
        break
    req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            mode = "ab" if resp.status == 206 else "wb"
            if mode == "wb":
                have = 0
            with open(part, mode) as f:
                while True:
                    chunk = resp.read(1 << 18)
                    if not chunk:
                        break
                    f.write(chunk)
        print(f"attempt {attempt}: have={os.path.getsize(part)}/{total}", flush=True)
    except Exception as ex:
        print(f"attempt {attempt}: {type(ex).__name__} {ex} (have={os.path.getsize(part) if os.path.exists(part) else 0})", flush=True)
        time.sleep(2)

assert os.path.getsize(part) == total, f"size mismatch {os.path.getsize(part)} != {total}"
os.replace(part, OUT)
print("SAVED", OUT, total)
