#!/usr/bin/env python3
"""Validate pipeline output; never crashes. Contract = hard gate; artifacts hard only if status=ok."""
import argparse, csv, json, sys
from pathlib import Path
def field_names(case):
    names=[]
    def add(x):
        if isinstance(x,dict):
            n=x.get("name") or x.get("field") or x.get("key")
            if n: add(str(n))
        elif isinstance(x,str) and x.strip() and x.strip() not in names: names.append(x.strip())
    oc=(case or {}).get("output_contract") if isinstance(case,dict) else None
    if isinstance(oc,list):
        for x in oc: add(x)
    elif isinstance(oc,dict):
        for k in ("fields","required","required_fields","properties"):
            v=oc.get(k)
            if isinstance(v,list):
                for x in v: add(x)
            elif isinstance(v,dict):
                for x in v: add(x)
        if not names:
            for k in oc:
                if k not in ("type","description"): add(k)
    return names
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--input",default="/input")
    ap.add_argument("--output",default="/app/output"); a,_=ap.parse_known_args()
    inp,out=Path(a.input),Path(a.output); checks=[]
    def chk(name,ok,detail="",hard=True):
        checks.append({"check":name,"ok":bool(ok),"detail":str(detail)[:300],"hard":hard})
    r={}; rj=out/"result.json"; chk("result.json exists",rj.exists())
    if rj.exists():
        try:
            r=json.loads(rj.read_text(encoding="utf-8")); chk("result.json parses",isinstance(r,dict))
        except Exception as e: chk("result.json parses",False,e)
    if not isinstance(r,dict): r={}
    chk("case_id present",bool(r.get("case_id")),r.get("case_id"))
    chk("status valid",r.get("status") in ("ok","partial","no_analysis"),r.get("status"))
    if r.get("status")=="partial": chk("partial has limits",bool(r.get("limits")))
    cj=None
    cand=inp/"case.json" if inp.is_dir() else inp.parent/"case.json"
    if cand.exists(): cj=cand
    elif inp.is_dir():
        f=sorted(inp.rglob("case.json")); cj=f[0] if f else None
    if cj:
        try:
            case=json.loads(cj.read_text(encoding="utf-8-sig",errors="replace"))
            if case.get("case_id"): chk("case_id matches",str(r.get("case_id"))==str(case.get("case_id")),r.get("case_id"))
            for name in field_names(case):
                chk(f"contract field {name}",name in r and r[name] not in (None,""),repr(r.get(name))[:80])
        except Exception as e: chk("case.json readable",False,e,hard=False)
    hard=r.get("status")=="ok"
    for f in ("report.md","cleaned.csv","stats_results.json","stats_table.md","figure.svg","figure.png","anomaly_list.csv","cleaning_log.json","caption.md","run_pipeline.py"):
        chk(f"artifact {f}",(out/f).exists() and (out/f).stat().st_size>0,hard=hard)
    try:
        if (out/"figure.png").exists() and (out/"figure.png").stat().st_size:
            chk("figure.png magic",(out/"figure.png").read_bytes()[:8]==b"\x89PNG\r\n\x1a\n",hard=hard)
        if (out/"figure.svg").exists() and (out/"figure.svg").stat().st_size:
            chk("figure.svg is svg","<svg" in (out/"figure.svg").read_text(encoding="utf-8",errors="replace")[:500],hard=hard)
        if (out/"cleaned.csv").exists() and isinstance(r.get("rows_after"),int):
            rows=list(csv.DictReader(open(out/"cleaned.csv",encoding="utf-8",errors="replace")))
            chk("cleaned rows == rows_after",len(rows)==r.get("rows_after"),f"{len(rows)} vs {r.get('rows_after')}",hard=hard)
        if (out/"stats_results.json").exists() and (out/"report.md").exists():
            st=json.loads((out/"stats_results.json").read_text(encoding="utf-8"))
            rep=(out/"report.md").read_text(encoding="utf-8",errors="replace"); p=st.get("primary") or {}
            if p.get("test") and not str(p["test"]).startswith("none"):
                chk("report names primary test",str(p["test"]).split(" (")[0] in rep,hard=hard)
                chk("result p_value same-source",r.get("p_value")==p.get("p_value"),hard=hard)
                chk("result effect same-source",r.get("effect_size")==p.get("effect_size"),hard=hard)
            chk("report interpretation boundaries","Interpretation boundaries" in rep,hard=False)
            chk("report reproducibility","Reproducibility" in rep,hard=False)
    except Exception as e: chk("cross-checks completed",False,e,hard=False)
    chk("checkpoints recorded",len(r.get("checkpoints") or [])>=1,hard=False)
    ok=all(c["ok"] for c in checks if c["hard"])
    print(json.dumps({"ok":ok,"passed":sum(c["ok"] for c in checks),"total":len(checks),
        "hard_failed":[c["check"] for c in checks if c["hard"] and not c["ok"]],"checks":checks},ensure_ascii=False,indent=2))
    return 0 if ok else 1
if __name__=="__main__":
    try: sys.exit(main())
    except Exception as e:
        print(json.dumps({"ok":False,"error":f"{type(e).__name__}: {e}"})); sys.exit(1)
