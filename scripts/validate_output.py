#!/usr/bin/env python3
"""Validate a pipeline output dir: contract fields, artifacts, same-source numbers."""
import argparse, csv, json, sys
from pathlib import Path
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--input",default="/input")
    ap.add_argument("--output",default="/app/output"); a=ap.parse_args()
    inp,out=Path(a.input),Path(a.output); checks=[]
    def chk(name,ok,detail=""): checks.append({"check":name,"ok":bool(ok),"detail":detail})
    rj=out/"result.json"; chk("result.json exists",rj.exists())
    if not rj.exists(): print(json.dumps(checks,indent=2)); return 1
    r=json.loads(rj.read_text(encoding="utf-8"))
    cj=inp/"case.json" if inp.is_dir() else inp.parent/"case.json"
    if cj.exists():
        case=json.loads(cj.read_text(encoding="utf-8-sig"))
        chk("case_id matches",r.get("case_id")==case.get("case_id"),str(r.get("case_id")))
        for f in (case.get("output_contract") or {}).get("fields",[]):
            name=f["name"] if isinstance(f,dict) else str(f)
            chk(f"contract field {name}",name in r and r[name] not in (None,""))
    for f in ("report.md","cleaned.csv","stats_results.json","stats_table.md","figure.svg",
              "figure.png","anomaly_list.csv","cleaning_log.json","caption.md","run_pipeline.py"):
        chk(f"artifact {f}",(out/f).exists() and (out/f).stat().st_size>0)
    if (out/"figure.png").exists():
        chk("figure.png magic",(out/"figure.png").read_bytes()[:8]==b"\x89PNG\r\n\x1a\n")
    if (out/"figure.svg").exists():
        chk("figure.svg is svg","<svg" in (out/"figure.svg").read_text(encoding="utf-8",errors="replace")[:200])
    if (out/"cleaned.csv").exists():
        rows=list(csv.DictReader(open(out/"cleaned.csv",encoding="utf-8")))
        chk("cleaned rows == rows_after",len(rows)==r.get("rows_after"),f"{len(rows)} vs {r.get('rows_after')}")
        chk("cleaned has _row_id/_flags",bool(rows) and "_row_id" in rows[0] and "_flags" in rows[0])
    if (out/"stats_results.json").exists() and (out/"report.md").exists():
        st=json.loads((out/"stats_results.json").read_text(encoding="utf-8"))
        rep=(out/"report.md").read_text(encoding="utf-8")
        p=st.get("primary") or {}
        if p.get("test") and not p["test"].startswith("none"):
            chk("report names primary test",p["test"].split(" (")[0] in rep)
            chk("result p_value same-source",r.get("p_value")==p.get("p_value"))
            chk("result effect same-source",r.get("effect_size")==p.get("effect_size"))
        chk("report has interpretation boundaries","Interpretation boundaries" in rep)
        chk("report has reproducibility","Reproducibility" in rep)
    chk("status valid",r.get("status") in ("ok","partial","no_analysis"),str(r.get("status")))
    if r.get("status")=="partial": chk("partial has limits",bool(r.get("limits")))
    chk("checkpoints recorded",len(r.get("checkpoints") or [])>=4)
    ok=all(c["ok"] for c in checks)
    print(json.dumps({"ok":ok,"passed":sum(c["ok"] for c in checks),"total":len(checks),"checks":checks},
                     ensure_ascii=False,indent=2))
    return 0 if ok else 1
if __name__=="__main__": sys.exit(main())
