#!/usr/bin/env python3
"""Download newest IPA artifact from the build workflow."""
import io, json, os, sys, urllib.request, zipfile
T = os.environ.get("GH_TOKEN", "")
R = "FukuaL/md3music-ios-build"
A = "https://api.github.com"
class NR(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, h, newurl):
        return urllib.request.Request(newurl)
OP = urllib.request.build_opener(NR)
def g(p):
    r = urllib.request.Request(A+p); r.add_header("Authorization","token "+T); r.add_header("Accept","application/vnd.github+json")
    with urllib.request.build_opener().open(r, timeout=60) as x: return json.loads(x.read())
run_id = g(f'/repos/{R}/actions/workflows/ios-unsigned.yml/runs?per_page=1')['workflow_runs'][0]['id']
arts = g(f'/repos/{R}/actions/runs/{run_id}/artifacts')['artifacts']
ipa = [a for a in arts if a['name']=='md3music-ios-unsigned'][0]
print('artifact id', ipa['id'], 'size', ipa['size_in_bytes'])
req = urllib.request.Request(f"{A}/repos/{R}/actions/artifacts/{ipa['id']}/zip")
req.add_header("Authorization", "token "+T)
with OP.open(req, timeout=180) as r:
    data = r.read()
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
z = zipfile.ZipFile(io.BytesIO(data))
z.extractall(out)
for n in z.namelist():
    p = os.path.join(out, n)
    print('extracted', n, os.path.getsize(p))
