#!/usr/bin/env python3
import io, json, os, re, sys, urllib.request, zipfile
T=os.environ.get("GH_TOKEN",""); R="FukuaL/md3music-ios-build"; A="https://api.github.com"
class NR(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,h,newurl): return urllib.request.Request(newurl)
OP=urllib.request.build_opener(NR)
def g(p):
    r=urllib.request.Request(A+p); r.add_header("Authorization","token "+T); r.add_header("Accept","application/vnd.github+json")
    with urllib.request.build_opener().open(r,timeout=60) as x: return json.loads(x.read())
run_id=sys.argv[1] if len(sys.argv)>1 else g(f'/repos/{R}/actions/workflows/ios-unsigned.yml/runs?per_page=1')['workflow_runs'][0]['id']
jid=g(f'/repos/{R}/actions/runs/{run_id}/jobs')['jobs'][0]['id']
r=urllib.request.Request(f"{A}/repos/{R}/actions/jobs/{jid}/logs"); r.add_header("Authorization","token "+T)
with OP.open(r,timeout=60) as x: raw=x.read()
try:
    z=zipfile.ZipFile(io.BytesIO(raw)); text='\n'.join(z.read(n).decode('utf-8','replace') for n in z.namelist())
except: text=raw.decode('utf-8','replace')
lines=text.splitlines()
pat=sys.argv[2] if len(sys.argv)>2 else 'force_load|libkugou|BUILD SUCCEEDED|error:'
for i,l in enumerate(lines):
    if re.search(pat,l,re.I) and ('export ' not in l or 'force_load' in l.lower()):
        print(f'{i+1}: {l[:300]}')
