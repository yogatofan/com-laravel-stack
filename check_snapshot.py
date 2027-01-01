"""Offline source and plan audit. No SSH or provisioning."""
import sys, json, hashlib
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/'scripts'))
import bench
def read(f):
    return json.loads((here/f).read_text())
def verify():
    record=read("study-fingerprint.json")
    assert bench.source_hash()==record["source_hash"]
    assert sorted(str(x.relative_to(here)) for x in bench.source_files())==sorted(record["files"])
    c=read("config/study.json")
    assert [r for k in ["B","C","D"] for r in bench.matrix(k,c)]==read("plans/main.json")
    for name,n in [("main",936),("double",360),("extension",96),("gate",8)]:
        a=read("plans/"+name+".json")
        assert n==len(a)==len({v["run_id"] for v in a}),name
    assert all(x["rate"]==4800 and x["stack"] in {"go","rust"} for x in read("plans/extension.json"))
    print("OK: frozen source",bench.source_hash(),"and 936 planned main runs")
if __name__=="__main__":
    if not __debug__:raise RuntimeError("Enable assertions")
    verify()
