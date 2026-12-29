#!/usr/bin/env python3
"""GitHub API helper. Token only from GH_TOKEN env."""
import base64
import json
import os
import sys
import urllib.request

TOKEN = os.environ.get("GH_TOKEN", "")
REPO = "FukuaL/md3music-ios-build"
API = "https://api.github.com"


def req(method, path, data=None):
    body = json.dumps(data).encode() if data is not None else None
    r = urllib.request.Request(API + path, data=body, method=method)
    r.add_header("Authorization", "token " + TOKEN)
    r.add_header("Accept", "application/vnd.github+json")
    if data is not None:
        r.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            out = resp.read()
            return resp.status, (json.loads(out) if out else {})
    except urllib.error.HTTPError as e:
        out = e.read()
        return e.code, (json.loads(out) if out else {})


def put_file(local, repo_path, message, branch="ios-port"):
    sha = None
    st, d = req("GET", f"/repos/{REPO}/contents/{repo_path}?ref={branch}")
    if st == 200:
        sha = d.get("sha")
    payload = {
        "message": message,
        "content": base64.b64encode(open(local, "rb").read()).decode(),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    st, d = req("PUT", f"/repos/{REPO}/contents/{repo_path}", payload)
    print("PUT", repo_path, st, d.get("content", {}).get("path", d.get("message")))


def dispatch(wf, ref="ios-port"):
    st, d = req("POST", f"/repos/{REPO}/actions/workflows/{wf}/dispatches", {"ref": ref})
    print("DISPATCH", wf, st, d.get("message", ""))


if __name__ == "__main__":
    if sys.argv[1] == "put":
        put_file(sys.argv[2], sys.argv[3], sys.argv[4])
    elif sys.argv[1] == "dispatch":
        dispatch(sys.argv[2])
