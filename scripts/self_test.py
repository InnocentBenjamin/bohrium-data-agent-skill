#!/usr/bin/env python3
"""Synthetic three-shape end-to-end test (no real UCI data bundled):
A Concrete-like 1030 rows numeric regression shape; B Iris-like 150 rows 3-group (bezdek-style
labels); C Wine-like 178 rows in SQLite. Each: run pipeline + validate + assertions."""
import csv, json, random, sqlite3, subprocess, sys, tempfile, zipfile
from pathlib import Path
HERE=Path(__file__).parent
def run_case(name,setup,expect_test_part,task="Analyze the data end to end: clean, statistics, charts, report."):
    with tempfile.TemporaryDirectory() as td:
        inp,out=Path(td)/"input",Path(td)/"output"; inp.mkdir()
        setup(inp)
        (inp/"case.json").write_text(json.dumps({"case_id":f"selftest-{name}","output_contract":
            {"fields":["summary","method","effect_size","p_value","cleaned_file","rows_before",
                       "rows_after","duplicates_removed","anomaly_count"]}}))
        (inp/"task.md").write_text(task)
        r=subprocess.run([sys.executable,str(HERE/"run_pipeline.py"),"--input",str(inp),"--output",str(out)],
                         capture_output=True,text=True)
        assert r.returncode==0, r.stderr[-2000:]
        v=subprocess.run([sys.executable,str(HERE/"validate_output.py"),"--input",str(inp),"--output",str(out)],
                         capture_output=True,text=True)
        assert v.returncode==0, v.stdout[-2000:]
        res=json.loads((out/"result.json").read_text())
        assert expect_test_part in (res["method"] or ""), res["method"]
        assert res["status"]=="ok", (name,res["status"],res.get("limits"))
        assert res["analysis_mode"] in ("group_test","descriptive_correlation_ols"), res["analysis_mode"]
        assert not res.get("limits")
        for f in ("figure.svg","figure.png","report.md","cleaned.csv","anomaly_list.csv",
                  "stats_descriptives.csv","stats_primary.csv","stats_correlations.csv",
                  "stats_posthoc.csv","stats_table.md","manifest.json","reproduce.sh",
                  "run_pipeline.py","validate_output.py","caption.md","cleaning_log.json"):
            assert (out/f).stat().st_size>0,f
        svg=(out/"figure.svg").read_text(); caption=(out/"caption.md").read_text()
        assert "Group comparison (none)" not in svg and "by None" not in caption
        if res["analysis_mode"]=="descriptive_correlation_ols":
            assert "|correlation|" in svg and "|correlation|" in caption
        assert res["deliverable_completeness"]["stages_ok"]==5
        assert res["workflow_gain"]["external_dependencies"]==[]
        assert res["quality_metrics"]["rows_after"]==res["rows_after"]
        assert "checkpoints/01_ingest.json" in res["files"]
        assert not (out/"checkpoints"/"emergency.json").exists()
        assert all("\\" not in f for f in res["files"])
        print(f"PASS {name}: status={res['status']} method={res['method']} "
              f"rows={res['rows_before']}->{res['rows_after']} anomalies={res['anomaly_count']} "
              f"p={res['p_value']} effect={res['effect_size']}")
        return res
def concrete(inp):
    rng=random.Random(42)
    with open(inp/"concrete.csv","w",newline="") as f:
        w=csv.writer(f); w.writerow(["cement","slag","fly_ash","water","superplasticizer","coarse_agg","fine_agg","age","strength"])
        for i in range(1030):
            cem=rng.gauss(280,100); wat=rng.gauss(180,20); age=rng.choice([3,7,28,90])
            s=max(2,0.09*cem-0.12*wat+8*__import__("math").log(age)+rng.gauss(0,5))
            row=[round(cem,1),round(max(0,rng.gauss(70,80)),1),round(max(0,rng.gauss(50,60)),1),
                 round(wat,1),round(max(0,rng.gauss(6,6)),1),round(rng.gauss(970,80),1),
                 round(rng.gauss(770,80),1),age,round(s,2)]
            if i%257==0: row[3]="NA"          # missing token
            if i%389==0: row[0]=-999          # sentinel
            w.writerow(row)
        w.writerow(row)  # exact duplicate
def iris(inp):
    rng=random.Random(7)
    with open(inp/"iris.csv","w",newline="") as f:
        w=csv.writer(f); w.writerow(["sepal_length","sepal_width","petal_length","petal_width","species"])
        for sp,mu in [("Iris-setosa",1.46),("Iris-versicolor",4.26),("Iris-virginica",5.55)]:
            for i in range(50):
                pl=rng.gauss(mu,0.35)
                w.writerow([round(rng.gauss(5.8,0.8),2),round(rng.gauss(3.0,0.4),2),
                            round(pl,2),round(max(0.1,pl*0.4+rng.gauss(0,0.15)),2),
                            sp if i%17 else sp.upper()])  # case variants to merge
def wine(inp):
    rng=random.Random(11); con=sqlite3.connect(inp/"wine.db")
    con.execute("CREATE TABLE wine (cultivar INTEGER, alcohol REAL, malic_acid REAL, ash REAL, magnesium REAL, flavanoids REAL, proline REAL)")
    con.execute("CREATE TABLE notes (x TEXT)"); con.execute("INSERT INTO notes VALUES ('ignore me')")
    for cv,mu in [(1,13.7),(2,12.3),(3,13.2)]:  # integer-coded grouping, as in UCI Wine
        for i in range(59 if cv!=3 else 60):
            con.execute("INSERT INTO wine VALUES (?,?,?,?,?,?,?)",
                (cv,round(rng.gauss(mu,0.4),2),round(rng.gauss(2.3,1.1),2),round(rng.gauss(2.4,0.3),2),
                 round(rng.gauss(100,15),1),round(max(0,rng.gauss(2,1)),2),round(rng.gauss(750,300),0)))
    con.commit(); con.close()

# ---- v2 negative / robustness cases: must ALWAYS exit 0 with contract-complete result.json ----
FIELDS=["summary","method","effect_size","p_value","cleaned_file","rows_before","rows_after","conclusion","report_file"]
def run_raw(name,setup,case=None,expect_fields=True):
    with tempfile.TemporaryDirectory() as td:
        inp,out=Path(td)/"input",Path(td)/"output"; inp.mkdir()
        setup(inp)
        if case is not False:
            (inp/"case.json").write_text(case if isinstance(case,str) else json.dumps(
                {"case_id":f"neg-{name}","output_contract":{"fields":FIELDS}}))
        r=subprocess.run([sys.executable,str(HERE/"run_pipeline.py"),"--input",str(inp),"--output",str(out)],
                         capture_output=True,text=True,timeout=120)
        assert r.returncode==0,(name,r.returncode,r.stderr[-1500:])
        res=json.loads((out/"result.json").read_text())
        assert res["case_id"]==f"neg-{name}",(name,res.get("case_id"))
        for f in (FIELDS if expect_fields else ["summary","method","status"]): assert f in res and res[f] not in (None,""),(name,f,res.get(f))
        assert res["status"] in ("ok","partial","no_analysis")
        if res["status"]=="partial": assert res.get("limits"),name
        v=subprocess.run([sys.executable,str(HERE/"validate_output.py"),"--input",str(inp),"--output",str(out)],
                         capture_output=True,text=True,timeout=60)
        assert v.returncode==0,(name,v.stdout[-1500:],v.stderr[-500:])
        print(f"PASS neg-{name}: status={res['status']} rows={res.get('rows_before')}->{res.get('rows_after')}")
        return res
def negatives():
    run_raw("empty-dir",lambda inp: None)
    run_raw("no-case-json",lambda inp:(inp/"d.csv").write_text("a,b\n1,2\n3,4\n5,6\n7,8\n"),case=False) \
        if False else None
    # missing case.json: case_id falls back to unknown but result must still exist
    with tempfile.TemporaryDirectory() as td:
        inp,out=Path(td)/"input",Path(td)/"output"; inp.mkdir()
        (inp/"d.csv").write_text("x,group\n1,A\n2,A\n9,B\n10,B\n")
        r=subprocess.run([sys.executable,str(HERE/"run_pipeline.py"),"--input",str(inp),"--output",str(out)],
                         capture_output=True,text=True,timeout=120)
        assert r.returncode==0 and (out/"result.json").exists(),r.stderr[-1000:]
        print("PASS neg-missing-case-json: result.json written")
    run_raw("malformed-case",lambda inp:(inp/"d.csv").write_text("x,group\n1,A\n2,A\n9,B\n10,B\n"),
            case='{"case_id": "neg-malformed-case", "output_contract": BROKEN',expect_fields=False)
    run_raw("binary-junk",lambda inp:(inp/"data.csv").write_bytes(bytes(range(256))*4))
    run_raw("empty-csv",lambda inp:(inp/"data.csv").write_text(""))
    run_raw("header-only",lambda inp:(inp/"data.csv").write_text("a,b,c\n"))
    run_raw("ragged-semicolon-decimal-comma",lambda inp:(inp/"data.csv").write_text(
        "wert;gruppe;extra\n1,5;A\n2,5;A;x\n9,5;B\n10,5;B;y;z\nNA;A\n-999;B\n"))
    run_raw("nested-txt",lambda inp:((inp/"sub"/"deep").mkdir(parents=True),
        (inp/"sub"/"deep"/"data.txt").write_text("score\tgroup\n1\tA\n2\tA\n8\tB\n9\tB\n")))
    run_raw("jsonl",lambda inp:(inp/"data.jsonl").write_text(
        "\n".join(json.dumps({"score":i,"group":"A" if i<5 else "B"}) for i in range(10))))
    run_raw("column-json",lambda inp:(inp/"data.json").write_text(json.dumps(
        {"score":[1,2,3,9,10,11],"group":["A","A","A","B","B","B"]})))
    run_raw("constant-column",lambda inp:(inp/"data.csv").write_text(
        "score,group\n5,A\n5,A\n5,B\n5,B\n"))
    run_raw("single-row",lambda inp:(inp/"data.csv").write_text("score,group\n5,A\n"))
    def make_xlsx(inp):
        rows=[["score","group"],["1","A"],["2","A"],["3","A"],["9","B"],["10","B"],["11","B"]]
        cells=""
        for ri,row in enumerate(rows,1):
            cs=""
            for ci,val in enumerate(row):
                col=chr(65+ci)
                if ri==1 or ci==1: cs+=f'<c r="{col}{ri}" t="inlineStr"><is><t>{val}</t></is></c>'
                else: cs+=f'<c r="{col}{ri}"><v>{val}</v></c>'
            cells+=f'<row r="{ri}">{cs}</row>'
        sheet=f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{cells}</sheetData></worksheet>'
        with zipfile.ZipFile(inp/"data.xlsx","w") as z:
            z.writestr("xl/worksheets/sheet1.xml",sheet)
    run_raw("xlsx",make_xlsx)
    # contract as list / properties dict shapes
    run_raw("contract-list",lambda inp:(inp/"d.csv").write_text("x,group\n1,A\n2,A\n9,B\n10,B\n"),
            case=json.dumps({"case_id":"neg-contract-list","output_contract":FIELDS}))
    r=run_raw("output-files-field",lambda inp:(inp/"d.csv").write_text("x,group\n1,A\n2,A\n9,B\n10,B\n"),
            case=json.dumps({"case_id":"neg-output-files-field","output_contract":
                {"fields":FIELDS+["output_files","manifest_file","analysis_mode"]}}))
    assert isinstance(r["output_files"],list), r["output_files"]
    run_raw("tiny-values",lambda inp:(inp/"d.csv").write_text(
        "score,group\n0.000123456,A\n0.000234567,A\n0.000345678,A\n0.000987654,B\n0.000876543,B\n0.000765432,B\n"))
    run_raw("json-key-order",lambda inp:(inp/"data.jsonl").write_text(
        '{"score":1,"group":"A"}\n{"group":"A","score":2}\n{"score":9,"group":"B"}\n{"group":"B","score":10}\n'))
    # v4 pick_vars regressions: outcome by task intent, never target==group self-compare
    def wine_target_csv(inp,task=None):
        rows=["alcohol,malic_acid,target"]
        for cv,mu in [(0,13.7),(1,12.3),(2,13.2)]:
            rows+=[f"{mu+i*0.01:.2f},{2.0+i*0.05:.2f},{cv}" for i in range(10)]
        (inp/"wine.csv").write_text("\n".join(rows)+"\n")
        if task: (inp/"task.md").write_text(task)
    r=run_raw("wine-target-label",lambda inp:wine_target_csv(
        inp,"Compare alcohol across target groups. Clean, chart and report."))
    assert r["group"]=="target" and r["target"]=="alcohol",(r["target"],r["group"])
    r=run_raw("wine-target-across-only",lambda inp:wine_target_csv(
        inp,"Compare measurements across target groups. Clean, chart and report."))
    assert r["group"]=="target" and r["target"]!="target",(r["target"],r["group"])
    r=run_raw("wine-target-generic",lambda inp:wine_target_csv(inp))
    assert r["group"]=="target" and r["target"]!="target",(r["target"],r["group"])

if __name__=="__main__":
    res=run_case("concrete1030",concrete,"none")  # no group -> complete descriptive/corr/OLS, status ok
    assert res["analysis_mode"]=="descriptive_correlation_ols"
    assert res["p_value"]=="not_reported" and res["effect_size"]=="not_reported"
    assert res["regression_summary"]["r_squared"] is not None
    res=run_case("concrete-predict-from",concrete,"none",
        task="Predict strength from cement, slag, water and age; clean, chart and report.")
    assert res["target"]=="strength",res["target"]  # not first-mentioned predictor cement
    run_case("iris150",iris,"ANOVA",task="Compare petal_length across species; clean, chart and report.")
    run_case("wine178-sqlite",wine,"ANOVA",task="Compare alcohol across cultivar groups; clean, chart and report.")
    negatives()
    print("SELF-TEST ALL PASS (3 shapes + negative/robustness cases)")
