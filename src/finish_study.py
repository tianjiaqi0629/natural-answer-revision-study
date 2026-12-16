"""Continue a live development batch, run the frozen test set, and export review evidence."""
import json
from pathlib import Path
import subprocess
import sys
import time
from run_dev import ROOT
from score_study import summarize

RUN=ROOT/"runs/full_v120_02"
SRC=Path(__file__).parent
def statuses(split):
    return list((RUN/split).glob("N*/*/status.json"))

def execute(split):
    subprocess.run([sys.executable,"-B","-X","utf8",str(SRC/"run_study.py"),split],cwd=ROOT,check=True)

def technical_retry(split):
    transient=("timed out","ConnectionResetError","ConnectionRefusedError","RemoteDisconnected","HTTP Error 503")
    paths=[p for p in statuses(split) if any(s in json.loads(p.read_text("utf8")).get("reason","") for s in transient)]
    if paths:
        for path in paths: path.replace(path.with_name("status.first_attempt.json"))
        execute(split)

def main():
    # The already running dev PID is passed by the launcher. Wait for it to release its case directories.
    import ctypes
    kernel=ctypes.windll.kernel32
    handle=kernel.OpenProcess(0x00100000,False,int(sys.argv[1]))
    if handle:
        while kernel.WaitForSingleObject(handle,30000)==258: pass
        kernel.CloseHandle(handle)
    for split,expected in (("dev",40),("test",160)):
        if len(statuses(split))!=expected: execute(split)
        technical_retry(split)
        if len(statuses(split))!=expected: raise RuntimeError(f"Incomplete {split} batch")
        summarize(RUN,split)
        if split=="dev":
            data=[(p.parent.name,json.loads(p.read_text("utf8"))) for p in statuses(split)]
            missing=[m for m in ("B","Bplus","C","D","R") if not any(mm==m and v["status"]=="complete" for mm,v in data)]
            if missing: raise RuntimeError(f"Development arms without usable output: {missing}")
if __name__=="__main__": main()

