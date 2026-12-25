#!/usr/bin/env python3
"""Synthetic three-shape end-to-end test (no real UCI data bundled):
A Concrete-like 1030 rows numeric regression shape; B Iris-like 150 rows 3-group (bezdek-style
labels); C Wine-like 178 rows in SQLite. Each: run pipeline + validate + assertions."""
import csv, json, random, sqlite3, subprocess, sys, tempfile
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
        assert res["status"] in ("ok","partial")
        for f in ("figure.svg","figure.png","report.md","cleaned.csv","anomaly_list.csv"):
            assert (out/f).stat().st_size>0,f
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
    con.execute("CREATE TABLE wine (cultivar TEXT, alcohol REAL, malic_acid REAL, ash REAL, magnesium REAL, flavanoids REAL, proline REAL)")
    con.execute("CREATE TABLE notes (x TEXT)"); con.execute("INSERT INTO notes VALUES ('ignore me')")
    for cv,mu in [("class_1",13.7),("class_2",12.3),("class_3",13.2)]:
        for i in range(59 if cv!="class_3" else 60):
            con.execute("INSERT INTO wine VALUES (?,?,?,?,?,?,?)",
                (cv,round(rng.gauss(mu,0.4),2),round(rng.gauss(2.3,1.1),2),round(rng.gauss(2.4,0.3),2),
                 round(rng.gauss(100,15),1),round(max(0,rng.gauss(2,1)),2),round(rng.gauss(750,300),0)))
    con.commit(); con.close()
if __name__=="__main__":
    run_case("concrete1030",concrete,"none")   # no group col -> descriptive+corr/regression, honest partial
    run_case("iris150",iris,"ANOVA",task="Compare petal_length across species; clean, chart and report.")
    run_case("wine178-sqlite",wine,"ANOVA",task="Compare alcohol across cultivar groups; clean, chart and report.")
    print("SELF-TEST ALL PASS (3 shapes)")
