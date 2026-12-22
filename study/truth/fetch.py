# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Fetch files one after another for one host; record url, size, Last-Modified, licence, md5, sha256, time. Resumes with Range."""
import sys,json,time,hashlib,os,urllib.request,datetime
from pathlib import Path
job=json.load(open(sys.argv[1])); out=Path(job["folder"]); out.mkdir(parents=True,exist_ok=True); man=out/"manifest.jsonl"
have={json.loads(l)["file"] for l in open(man)} if man.exists() else set()
for f in job["files"]:
    if f["name"] in have: continue
    p=out/f["name"]; part=p.with_name(p.name+".part"); H={"User-Agent":"research-download/1.0"}; lm=None; total=None
    for attempt in range(40):
        try:
            n=part.stat().st_size if part.exists() else 0
            r=urllib.request.Request(f["url"],headers={**H,**({"Range":f"bytes={n}-"} if n else {})})
            with urllib.request.urlopen(r,timeout=120) as u:
                if n and u.status!=206: part.unlink(); n=0; raise OSError("no range support, starting again")
                lm=u.headers.get("Last-Modified"); L=u.headers.get("Content-Length"); total=n+int(L) if L else None
                ct=u.headers.get("Content-Type","")
                if "text/html" in ct: raise SystemExit(f["name"] + ": an HTML page, not a file (login?)")
                with open(part,"ab") as w:
                    while True:
                        b=u.read(1<<22)
                        if not b: break
                        w.write(b)
            if total is None or part.stat().st_size==total: break
        except SystemExit: raise
        except Exception as e:
            print(f["name"],"retry",attempt,e,flush=True); time.sleep(min(300,10*(attempt+1)))
    else: raise SystemExit("gave up on "+f["name"])
    s,m=hashlib.sha256(),hashlib.md5()
    with open(part,"rb") as fh:
        for b in iter(lambda:fh.read(1<<24),b""): s.update(b); m.update(b)
    if f.get("md5") and f["md5"]!=m.hexdigest(): raise SystemExit("md5 mismatch "+f["name"])
    if f.get("size") and f["size"]!=part.stat().st_size: raise SystemExit("size mismatch "+f["name"])
    part.rename(p)
    with open(man,"a") as w: w.write(json.dumps({"file":f["name"],"url":f["url"],"size":p.stat().st_size,"last_modified":lm,"md5":m.hexdigest(),"md5_published":bool(f.get("md5")),"sha256":s.hexdigest(),"licence":job["licence"],"source":job["source"],"fetched_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")})+"\n")
    print("ok",f["name"],p.stat().st_size,flush=True)
print("JOBDONE",flush=True)
