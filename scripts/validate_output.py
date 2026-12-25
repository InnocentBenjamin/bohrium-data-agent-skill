#!/usr/bin/env python3
"""Validate pipeline output; never crashes. Contract = hard gate; artifacts hard only if status=ok."""
import argparse, csv, hashlib, json, re, sys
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
    if isinstance(case,dict):
        for k in ("fields","required_fields"):
            v=case.get(k)
            if isinstance(v,list):
                for x in v: add(x)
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
    for f in ("report.md","cleaned.csv","stats_results.json","stats_table.md","stats_descriptives.csv",
              "stats_primary.csv","stats_correlations.csv","stats_posthoc.csv","figure.svg","figure.png",
              "anomaly_list.csv","cleaning_log.json","caption.md","manifest.json","reproduce.sh",
              "run_pipeline.py","validate_output.py"):
        chk(f"artifact {f}",(out/f).exists() and (out/f).stat().st_size>0,hard=hard)
    if hard:
        chk("ok has analysis_mode",r.get("analysis_mode") in
            ("group_test","descriptive_correlation_ols","descriptive_only"),r.get("analysis_mode"))
        chk("ok has no limits",not r.get("limits"),r.get("limits"))
        dc=r.get("deliverable_completeness") or {}
        chk("ok stages 5/5",dc.get("stages_ok")==5,dc.get("stage_status"))
        chk("gain fields present",bool(r.get("workflow_gain")) and bool(r.get("quality_metrics"))
            and bool(r.get("non_fabrication_guards")))
    try:
        if (out/"figure.png").exists() and (out/"figure.png").stat().st_size:
            chk("figure.png magic",(out/"figure.png").read_bytes()[:8]==b"\x89PNG\r\n\x1a\n",hard=True)
        if (out/"figure.svg").exists() and (out/"figure.svg").stat().st_size:
            chk("figure.svg is svg","<svg" in (out/"figure.svg").read_text(encoding="utf-8",errors="replace")[:500],hard=True)
        if (out/"cleaned.csv").exists() and isinstance(r.get("rows_after"),int):
            with open(out/"cleaned.csv",encoding="utf-8",errors="replace",newline="") as fh:
                rd=csv.DictReader(fh); rows=list(rd); header=rd.fieldnames or []
            chk("cleaned rows == rows_after",len(rows)==r.get("rows_after"),f"{len(rows)} vs {r.get('rows_after')}",hard=True)
            if r.get("rows_after"):
                chk("cleaned has _row_id/_flags","_row_id" in header and "_flags" in header,header[:3],hard=True)
            miss=sum(1 for row in rows for k,v in row.items()
                     if k not in ("_row_id","_flags") and str(v).strip()=="")
            if isinstance(r.get("missing_cells"),int):
                chk("missing_cells same-source",miss==r["missing_cells"],f"{miss} vs {r['missing_cells']}",hard=True)
        if (out/"stats_results.json").exists() and (out/"report.md").exists():
            st=json.loads((out/"stats_results.json").read_text(encoding="utf-8"))
            rep=(out/"report.md").read_text(encoding="utf-8",errors="replace"); p=st.get("primary") or {}
            if p.get("test") and not str(p["test"]).startswith("none"):
                chk("report names primary test",str(p["test"]).split(" (")[0] in rep,hard=True)
                chk("result p_value same-source",r.get("p_value")==p.get("p_value"),hard=True)
                chk("result effect same-source",r.get("effect_size")==p.get("effect_size"),hard=True)
            elif st.get("analysis_mode")=="descriptive_correlation_ols":
                chk("no-group p/effect not_reported",r.get("p_value")=="not_reported"
                    and r.get("effect_size")=="not_reported",hard=True)
                chk("report no-group honesty","No between-group hypothesis test" in rep,hard=True)
                reg=st.get("regression") or {}
                if reg:
                    chk("regression same-source",(r.get("regression_summary") or {}).get("r_squared")==reg.get("r_squared"),hard=True)
                    chk("report names predictor",str(reg.get("predictor")) in rep,hard=True)
            chk("report rows same-source",str(r.get("rows_before")) in rep and str(r.get("rows_after")) in rep,hard=False)
            chk("no p=0 fabrication",not re.search(r"p\s*=\s*0(?:\.0+)?(?![0-9.])",rep),hard=True)
            # stats CSVs agree with stats_results.json
            if (out/"stats_descriptives.csv").exists():
                with open(out/"stats_descriptives.csv",encoding="utf-8",newline="") as fh:
                    drows=list(csv.DictReader(fh))
                chk("stats_descriptives rows",len(drows)==len(st.get("descriptives") or {}),
                    f"{len(drows)} vs {len(st.get('descriptives') or {})}",hard=True)
            if (out/"stats_correlations.csv").exists():
                with open(out/"stats_correlations.csv",encoding="utf-8",newline="") as fh:
                    crows=list(csv.DictReader(fh))
                chk("stats_correlations rows",len(crows)==len(st.get("correlations") or []),hard=True)
                if crows and st.get("correlations"):
                    chk("top correlation same-source",
                        abs(float(crows[0]["pearson_r"])-st["correlations"][0]["pearson_r"])<1e-6,hard=True)
            if (out/"anomaly_list.csv").exists() and isinstance(r.get("anomaly_count"),int):
                with open(out/"anomaly_list.csv",encoding="utf-8",newline="") as fh:
                    arows=list(csv.DictReader(fh))
                chk("anomaly rows == anomaly_count",len(arows)==r["anomaly_count"],
                    f"{len(arows)} vs {r['anomaly_count']}",hard=True)
            if (out/"figure.svg").exists() and st.get("target"):
                svg=(out/"figure.svg").read_text(encoding="utf-8",errors="replace")
                chk("figure.svg labels target",str(st["target"]) in svg,hard=True)
            if (out/"manifest.json").exists():
                man=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
                bad=[]
                for a in man.get("artifacts",[]):
                    fp=out/a["path"]
                    if not fp.exists() or hashlib.sha256(fp.read_bytes()).hexdigest()!=a["sha256"]:
                        bad.append(a["path"])
                chk("manifest hashes verify",not bad,bad[:3],hard=True)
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
