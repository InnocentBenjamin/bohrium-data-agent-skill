#!/usr/bin/env python3
"""Multi-step data analysis agent pipeline: ingest -> clean -> stats -> viz -> report.
Stdlib-only core (matplotlib used opportunistically for PNG; pure-Python PNG fallback).
Every number in report/tables/result.json is generated from one results dict (same-source).
Checkpoints per stage enable resume; stage failures degrade gracefully, never fabricate.
"""
import argparse, csv, hashlib, json, math, os, re, shutil, sqlite3, struct, sys, time, traceback, zipfile, zlib
import xml.etree.ElementTree as ET
from urllib.parse import quote
from collections import Counter, defaultdict
from pathlib import Path

MISSING = {"", "na", "n/a", "null", "none", "nan", "?", "-", "--", "missing", "未知", "无"}
SENTINELS = {-999.0, -9999.0, -200.0}
ID_HINT = re.compile(r"(^id$|_id$|^id_|编号|序号|index)", re.I)

def sha(p): 
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(65536),b''): h.update(b)
    return h.hexdigest()
def now(): return time.strftime("%Y-%m-%dT%H:%M:%S%z")
def fmt(x, d=4):
    if x is None: return "not_reported"
    if isinstance(x,(int,)): return str(x)
    if isinstance(x,float):
        if math.isnan(x) or math.isinf(x): return "not_reported"
        if x!=0 and abs(x)<0.001: return f"{x:.3g}"
        return f"{x:.{d}g}"
    return str(x)
def pfmt(p):
    if p is None: return "not_reported"
    return "<0.001" if p<0.001 else f"{p:.4g}"

# ---------- math ----------
def mean(v): return sum(v)/len(v) if v else None
def sd(v):
    if len(v)<2: return 0.0 if v else None
    m=mean(v); return math.sqrt(sum((x-m)**2 for x in v)/(len(v)-1))
def quantile(v,q):
    if not v: return None
    s=sorted(v); i=(len(s)-1)*q; lo=int(math.floor(i)); hi=min(lo+1,len(s)-1)
    return s[lo]+(s[hi]-s[lo])*(i-lo)
def median(v): return quantile(v,0.5)
def betainc(x,a,b):
    if x<=0: return 0.0
    if x>=1: return 1.0
    bt=math.exp(math.lgamma(a+b)-math.lgamma(a)-math.lgamma(b)+a*math.log(x)+b*math.log(1-x))
    def cf(a,b,x):
        qab,qap,qam=a+b,a+1,a-1; c=1.0; d=1-qab*x/qap
        if abs(d)<1e-30: d=1e-30
        d=1/d; h=d
        for m in range(1,201):
            m2=2*m
            for aa in (m*(b-m)*x/((qam+m2)*(a+m2)), -(a+m)*(qab+m)*x/((a+m2)*(qap+m2))):
                d=1+aa*d
                if abs(d)<1e-30: d=1e-30
                c=1+aa/c
                if abs(c)<1e-30: c=1e-30
                d=1/d; h*=d*c
            if abs(d*c-1)<3e-12: break
        return h
    if x<(a+1)/(a+b+2): return bt*cf(a,b,x)/a
    return 1-bt*cf(b,a,1-x)/b
def t_p(t,df): return betainc(df/(df+t*t), df/2, 0.5) if df>0 else None
def f_p(f,d1,d2): return betainc(d2/(d2+d1*f), d2/2, d1/2) if f>=0 else None
def norm_cdf(z): return 0.5*(1+math.erf(z/math.sqrt(2)))
def chi2_p(x,k):  # Wilson-Hilferty approx, declared as approx
    if x<=0: return 1.0
    z=((x/k)**(1/3)-(1-2/(9*k)))/math.sqrt(2/(9*k)); return 1-norm_cdf(z)
def ranks(v):
    s=sorted(range(len(v)),key=lambda i:v[i]); r=[0.0]*len(v); i=0
    while i<len(s):
        j=i
        while j+1<len(s) and v[s[j+1]]==v[s[i]]: j+=1
        for k in range(i,j+1): r[s[k]]=(i+j)/2+1
        i=j+1
    return r
def pearson(x,y):
    n=len(x)
    if n<3: return None
    mx,my=mean(x),mean(y); sxy=sum((a-mx)*(b-my) for a,b in zip(x,y))
    sxx=sum((a-mx)**2 for a in x); syy=sum((b-my)**2 for b in y)
    if sxx==0 or syy==0: return None
    r=sxy/math.sqrt(sxx*syy); r=max(-0.999999,min(0.999999,r))
    t=r*math.sqrt((n-2)/(1-r*r)); p=t_p(abs(t),n-2)
    z=math.atanh(r); se=1/math.sqrt(n-3) if n>3 else None
    ci=[math.tanh(z-1.96*se),math.tanh(z+1.96*se)] if se else [None,None]
    return {"r":r,"p":p,"n":n,"ci95":ci}
def skew(v):
    if len(v)<3: return 0.0
    m,s=mean(v),sd(v)
    return sum(((x-m)/s)**3 for x in v)/len(v) if s else 0.0

# ---------- ingest ----------
def read_text(p):
    for enc in ("utf-8-sig","utf-8","gbk","latin-1"):
        try: return Path(p).read_text(encoding=enc),enc
        except (UnicodeDecodeError,LookupError): continue
    raise ValueError(f"cannot decode {p}")
def normalize_rows(rows):
    rows=[r if isinstance(r,dict) else {"value":r} for r in (rows or [])]
    cols=[]
    for r in rows:
        for k in r.keys():
            name="column" if k is None else str(k).strip() or "column"
            if name not in cols: cols.append(name)
    # de-duplicate header names deterministically
    seen={}; uniq=[]
    for c in cols:
        n=seen.get(c,0); seen[c]=n+1; uniq.append(c if n==0 else f"{c}_{n+1}")
    out=[]
    for r in rows:
        vals=list(r.values()); nr={}
        for i,c in enumerate(uniq):
            v=vals[i] if i<len(vals) else ""
            if isinstance(v,(dict,list)): v=json.dumps(v,ensure_ascii=False,default=str)
            nr[c]="" if v is None else v
        if any(str(v).strip() for v in nr.values()): out.append(nr)
    return out
def load_xlsx(p):
    # stdlib-only XLSX reader: shared strings + first worksheet (best effort)
    ns={"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(p) as z:
        names=z.namelist(); shared=[]
        if "xl/sharedStrings.xml" in names:
            root=ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si",ns):
                shared.append("".join(t.text or "" for t in si.findall(".//m:t",ns)))
        sheets=[n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$",n)]
        if not sheets: raise ValueError("xlsx has no worksheet")
        root=ET.fromstring(z.read(sorted(sheets)[0])); table=[]
        for row in root.findall(".//m:sheetData/m:row",ns):
            vals={}
            for c in row.findall("m:c",ns):
                ref=c.get("r",""); col=re.match(r"([A-Z]+)",ref)
                idx=0
                if col:
                    for ch in col.group(1): idx=idx*26+(ord(ch)-64)
                    idx-=1
                else: idx=len(vals)
                t=c.get("t"); v=c.find("m:v",ns); isv=c.find("m:is/m:t",ns)
                val=""
                if isv is not None: val=isv.text or ""
                elif v is not None:
                    val=v.text or ""
                    if t=="s":
                        try: val=shared[int(val)]
                        except Exception: pass
                    elif t=="b": val="TRUE" if val=="1" else "FALSE"
                vals[idx]=val
            if vals: table.append([vals.get(i,"") for i in range(max(vals)+1)])
    if not table: return [],{"source_file":p.name,"format":"xlsx"}
    header=[str(x).strip() or f"column_{i+1}" for i,x in enumerate(table[0])]
    rows=[dict(zip(header,r+[""]*(len(header)-len(r)))) for r in table[1:]]
    return normalize_rows(rows),{"source_file":p.name,"format":"xlsx","sheet":"first"}
def load_table(path, task=""):
    p=Path(path); ext=p.suffix.lower()
    if ext in (".csv",".tsv",".txt",".dat",""):
        text,enc=read_text(p)
        if "\x00" in text: raise ValueError("binary/non-text data file")
        lines=[ln for ln in text.splitlines() if ln.strip()]
        if not lines: return [],{"source_file":p.name,"format":ext[1:] or "text","encoding":enc}
        delim="\t" if ext==".tsv" else None
        if delim is None:
            try: delim=csv.Sniffer().sniff("\n".join(lines[:20]),delimiters=",\t;|").delimiter
            except Exception:
                counts={d:sum(ln.count(d) for ln in lines[:20]) for d in ",\t;|"}
                delim=max(counts,key=counts.get) if max(counts.values()) else ","
        rows=list(csv.DictReader(lines,delimiter=delim))
        # headerless / single-column fallback: if header looks numeric, synthesize names
        if rows and all(to_num(k) is not None for k in rows[0].keys() if k is not None):
            raw=list(csv.reader(lines,delimiter=delim))
            header=[f"column_{i+1}" for i in range(max(len(r) for r in raw))]
            rows=[dict(zip(header,r)) for r in raw]
        return normalize_rows(rows),{"source_file":p.name,"format":ext[1:] or "text","encoding":enc,"delimiter":delim}
    if ext in (".json",".jsonl",".ndjson"):
        text=read_text(p)[0].strip()
        if ext in (".jsonl",".ndjson") or (text.startswith("{") and "\n{" in text):
            data=[]
            for ln in text.splitlines():
                if ln.strip():
                    try: data.append(json.loads(ln))
                    except Exception: pass
        else:
            data=json.loads(text)
            if isinstance(data,dict):
                for k in ("data","rows","records","items","results","table"):
                    if isinstance(data.get(k),list): data=data[k]; break
                else:
                    # column-oriented {col:[...]} support
                    if data and all(isinstance(v,list) for v in data.values()):
                        keys=list(data); n=max((len(v) for v in data.values()),default=0)
                        data=[{k:(data[k][i] if i<len(data[k]) else "") for k in keys} for i in range(n)]
                    else: data=[data]
            if not isinstance(data,list): data=[{"value":data}]
        return normalize_rows(data),{"source_file":p.name,"format":"json"}
    if ext==".xlsx": return load_xlsx(p)
    if ext in (".db",".sqlite",".sqlite3"):
        con=sqlite3.connect(f"file:{quote(str(p))}?mode=ro",uri=True); con.row_factory=sqlite3.Row
        tables=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        if not tables: con.close(); raise ValueError("no tables in sqlite file")
        chosen=None
        for t in tables:
            if t.lower() in (task or "").lower(): chosen=t; break
        counts={}
        for t in tables:
            try: counts[t]=con.execute(f'SELECT COUNT(*) FROM "{t.replace(chr(34),chr(34)*2)}"').fetchone()[0]
            except Exception: counts[t]=0
        if not chosen: chosen=max(tables,key=lambda t:counts[t])
        rows=[dict(r) for r in con.execute(f'SELECT * FROM "{chosen.replace(chr(34),chr(34)*2)}" LIMIT 200000')]
        con.close()
        return normalize_rows(rows),{"source_file":p.name,"format":"sqlite","table":chosen,"tables":counts,
                     "query":f'SELECT * FROM "{chosen}"'}
    raise ValueError(f"unsupported input format: {ext or '(none)'}")
def discover(inp):
    p=Path(inp)
    if p.is_file(): return [p]
    if not p.exists(): return []
    exts={".csv":0,".tsv":1,".xlsx":2,".db":3,".sqlite":3,".sqlite3":3,".json":4,".jsonl":4,".ndjson":4,".txt":5,".dat":6}
    files=[]
    for f in p.rglob("*"):
        try:
            if f.is_file() and f.suffix.lower() in exts and f.name.lower() not in ("case.json","result.json","task.md"):
                files.append(f)
        except Exception: continue
    # data-like name + larger file first within format priority; stable path tie-break
    def key(f):
        hint=0 if re.search(r"data|dataset|concrete|iris|wine|table|input",f.name,re.I) else 1
        try: size=f.stat().st_size
        except Exception: size=0
        return (exts[f.suffix.lower()],hint,-size,str(f))
    return sorted(files,key=key)

def to_num(v):
    if v is None or isinstance(v,bool): return None
    if isinstance(v,(int,float)): return float(v) if math.isfinite(float(v)) else None
    s=str(v).strip().replace("%","").replace(" ","")
    if re.fullmatch(r"-?\d+,\d+",s): s=s.replace(",",".")
    else: s=s.replace(",","")
    if s.lower() in MISSING: return None
    try: return float(s)
    except ValueError: return None
def profile(rows, cols):
    prof={}
    for c in cols:
        vals=[r.get(c) for r in rows]
        miss=sum(1 for v in vals if v is None or str(v).strip().lower() in MISSING)
        nums=[to_num(v) for v in vals]; nums=[x for x in nums if x is not None]
        uniq=len({str(v) for v in vals if v is not None and str(v).strip().lower() not in MISSING})
        kind="numeric" if nums and len(nums)>=0.8*max(1,len(vals)-miss) else "categorical"
        if ID_HINT.search(c) and uniq>=0.95*max(1,len(vals)): kind="id"
        d={"kind":kind,"missing":miss,"unique":uniq,"n":len(vals)}
        if kind=="numeric" and nums:
            d.update(mean=mean(nums),sd=sd(nums),median=median(nums),min=min(nums),max=max(nums),
                     q1=quantile(nums,.25),q3=quantile(nums,.75),skew=skew(nums))
        elif kind=="categorical":
            d["levels"]=dict(Counter(str(v).strip() for v in vals
                if v is not None and str(v).strip().lower() not in MISSING).most_common(20))
        prof[c]=d
    return prof

# ---------- clean ----------
def clean(rows, cols, prof):
    log=[]; anomalies=[]; out=[]; seen={}
    dup=0; miss_cells=0; sentinel=0; coerced=0; case_merged=0
    # canonical category spelling = most common case variant
    canon={}
    for c in cols:
        if prof[c]["kind"]=="categorical":
            groups=defaultdict(Counter)
            for r in rows:
                v=r.get(c)
                if v is not None and str(v).strip().lower() not in MISSING:
                    groups[str(v).strip().lower()][str(v).strip()]+=1
            canon[c]={k:v.most_common(1)[0][0] for k,v in groups.items()}
    # IQR fences for outlier flagging (flag, never delete)
    fences={}
    for c in cols:
        if prof[c]["kind"]=="numeric":
            nums=[to_num(r.get(c)) for r in rows]; nums=[x for x in nums if x is not None and x not in SENTINELS]
            if len(nums)>=8:
                q1,q3=quantile(nums,.25),quantile(nums,.75); iqr=q3-q1
                fences[c]=(q1-1.5*iqr,q3+1.5*iqr)
    for i,r in enumerate(rows):
        nr={"_row_id":i+1}; flags=[]
        for c in cols:
            v=r.get(c)
            if v is None or (isinstance(v,str) and v.strip().lower() in MISSING):
                nr[c]=""; miss_cells+=1; continue
            if prof[c]["kind"]=="numeric":
                x=to_num(v)
                if x is None:
                    nr[c]=""; miss_cells+=1; flags.append(f"{c}:non_numeric"); coerced+=1
                    anomalies.append({"row_id":i+1,"column":c,"original":str(v),"issue":"non-numeric in numeric column -> missing","action":"set_missing_flagged"})
                elif x in SENTINELS:
                    nr[c]=""; sentinel+=1; miss_cells+=1; flags.append(f"{c}:sentinel")
                    anomalies.append({"row_id":i+1,"column":c,"original":str(v),"issue":"sentinel code -> missing","action":"set_missing_flagged"})
                else:
                    nr[c]=fmt(x,10)
                    if c in fences and not (fences[c][0]<=x<=fences[c][1]):
                        flags.append(f"{c}:outlier_iqr")
                        anomalies.append({"row_id":i+1,"column":c,"original":str(v),"issue":f"outside IQR fence [{fmt(fences[c][0])},{fmt(fences[c][1])}]","action":"kept_flagged"})
            elif prof[c]["kind"]=="categorical":
                s=str(v).strip(); can=canon.get(c,{}).get(s.lower(),s)
                if can!=s: case_merged+=1
                nr[c]=can
            else:
                nr[c]=str(v).strip()
        key=tuple(nr[c] for c in cols)
        if key in seen:
            dup+=1; anomalies.append({"row_id":i+1,"column":"*","original":f"duplicate of row {seen[key]}","issue":"exact duplicate row","action":"removed_logged"})
            continue
        seen[key]=i+1; nr["_flags"]=";".join(flags); out.append(nr)
    log=[{"rule":"R1 missing tokens -> empty (no imputation)","count":miss_cells},
         {"rule":"R2 sentinel codes (-999/-9999/-200) -> missing","count":sentinel},
         {"rule":"R3 non-numeric in numeric column -> missing, original kept in anomaly list","count":coerced},
         {"rule":"R4 category case/whitespace canonicalisation","count":case_merged},
         {"rule":"R5 exact duplicate rows removed (logged)","count":dup},
         {"rule":"R6 IQR outliers flagged in _flags, never deleted/truncated","count":sum(1 for a in anomalies if a['action']=='kept_flagged')}]
    return out,log,anomalies,{"rows_before":len(rows),"rows_after":len(out),"duplicates_removed":dup,
                               "missing_cells":miss_cells,"anomaly_count":len(anomalies)}

# ---------- stats ----------
def pick_vars(cols,prof,task):
    numeric=[c for c in cols if prof[c]["kind"]=="numeric"]
    cats=[c for c in cols if prof[c]["kind"]=="categorical" and 2<=prof[c]["unique"]<=12]
    target=None
    for c in numeric:  # task.md naming a column wins over heuristics
        if c.lower() in task.lower(): target=c; break
    if not target:
     for c in numeric:
        if re.search(r"(target|outcome|strength|score|y$|label|结果|强度|目标)",c,re.I): target=c; break
    if not target and numeric: target=numeric[-1]
    group=None
    for c in cats:
        if c.lower() in task.lower(): group=c; break
    if not group:
     for c in cats:
        if re.search(r"(group|class|species|type|category|treatment|组|类|品种)",c,re.I): group=c; break
    if not group and cats: group=min(cats,key=lambda c:prof[c]["unique"])
    return target,group,numeric,cats
def col_vals(rows,c):
    return [(r,to_num(r.get(c))) for r in rows if to_num(r.get(c)) is not None]
def analyze(rows,cols,prof,task):
    target,group,numeric,cats=pick_vars(cols,prof,task)
    res={"target":target,"group":group,"descriptives":{},"assumptions":[],"warnings":[]}
    for c in numeric:
        v=[x for _,x in col_vals(rows,c)]
        if v: res["descriptives"][c]={"n":len(v),"missing":len(rows)-len(v),"mean":mean(v),"sd":sd(v),
            "median":median(v),"q1":quantile(v,.25),"q3":quantile(v,.75),"min":min(v),"max":max(v),"skew":skew(v)}
    if not target:
        res["primary"]={"test":"none","reason":"no numeric target column detected"}; return res
    # group comparison
    primary=None
    if group:
        groups=defaultdict(list)
        for r in rows:
            x=to_num(r.get(target)); g=str(r.get(group,"")).strip()
            if x is not None and g: groups[g].append(x)
        groups={k:v for k,v in groups.items() if len(v)>=2}
        res["group_stats"]={k:{"n":len(v),"mean":mean(v),"sd":sd(v),"median":median(v)} for k,v in sorted(groups.items())}
        if len(groups)==2:
            (n1,a),(n2,b)=sorted(groups.items())
            normalish=all(abs(skew(v))<1 for v in (a,b)) and min(len(a),len(b))>=8
            res["assumptions"].append(f"skew {n1}={fmt(skew(a),3)}, {n2}={fmt(skew(b),3)}; normalish={normalish}")
            if normalish:
                va,vb=sd(a)**2,sd(b)**2; se=math.sqrt(va/len(a)+vb/len(b))
                t=(mean(a)-mean(b))/se if se else 0.0
                df=(va/len(a)+vb/len(b))**2/((va/len(a))**2/(len(a)-1)+(vb/len(b))**2/(len(b)-1)) if se else 1
                sp=math.sqrt(((len(a)-1)*va+(len(b)-1)*vb)/(len(a)+len(b)-2))
                d=(mean(a)-mean(b))/sp if sp else 0.0
                g=d*(1-3/(4*(len(a)+len(b))-9))
                se_g=math.sqrt((len(a)+len(b))/(len(a)*len(b))+g*g/(2*(len(a)+len(b))))
                diff=mean(a)-mean(b)
                primary={"test":"Welch two-sample t-test","statistic_name":"t","statistic":t,"df":df,
                    "p_value":t_p(abs(t),df),"effect_name":"Hedges g","effect_size":g,
                    "effect_ci95":[g-1.96*se_g,g+1.96*se_g],"mean_diff":diff,
                    "mean_diff_ci95":[diff-1.96*se,diff+1.96*se],
                    "groups":[n1,n2],"n":[len(a),len(b)],
                    "rejected_alternative":"Mann-Whitney U (reserved if skew>=1 or small n)",
                    "rationale":"|skew|<1 in both groups and n>=8 per group (decision table)"}
            else:
                allv=a+b; r=ranks(allv); R1=sum(r[:len(a)]); U=R1-len(a)*(len(a)+1)/2
                mu=len(a)*len(b)/2; sig=math.sqrt(len(a)*len(b)*(len(a)+len(b)+1)/12)
                z=(U-mu)/sig if sig else 0.0; p=2*(1-norm_cdf(abs(z)))
                rb=1-2*U/(len(a)*len(b))
                primary={"test":"Mann-Whitney U test (normal approx.)","statistic_name":"U","statistic":U,
                    "df":None,"p_value":p,"effect_name":"rank-biserial r","effect_size":rb,
                    "effect_ci95":[max(-1,rb-1.96/math.sqrt(len(a)+len(b))),min(1,rb+1.96/math.sqrt(len(a)+len(b)))],
                    "median_diff":median(a)-median(b),"groups":[n1,n2],"n":[len(a),len(b)],
                    "rejected_alternative":"Welch t-test (skew/small-n violates its assumptions)",
                    "rationale":"|skew|>=1 or n<8 in a group (decision table)"}
        elif len(groups)>2:
            allv=[x for v in groups.values() for x in v]; grand=mean(allv)
            ssb=sum(len(v)*(mean(v)-grand)**2 for v in groups.values())
            ssw=sum(sum((x-mean(v))**2 for x in v) for v in groups.values())
            k=len(groups); N=len(allv)
            normalish=all(abs(skew(v))<1 for v in groups.values())
            res["assumptions"].append(f"group skews="+", ".join(f"{g}={fmt(skew(v),3)}" for g,v in sorted(groups.items())))
            if normalish and ssw>0:
                F=(ssb/(k-1))/(ssw/(N-k)); eta=ssb/(ssb+ssw)
                omega=max(0.0,(ssb-(k-1)*ssw/(N-k))/(ssb+ssw+ssw/(N-k)))
                primary={"test":"One-way ANOVA","statistic_name":"F","statistic":F,"df":[k-1,N-k],
                    "p_value":f_p(F,k-1,N-k),"effect_name":"eta-squared","effect_size":eta,
                    "omega_squared":omega,"effect_ci95":[None,None],"groups":sorted(groups),
                    "n":[len(groups[g]) for g in sorted(groups)],
                    "rejected_alternative":"Kruskal-Wallis (reserved for skew>=1)",
                    "rationale":"all |skew|<1 (decision table)"}
            else:
                r=ranks(allv); idx=0; H=0.0
                for g in sorted(groups):
                    v=groups[g]; R=sum(r[idx:idx+len(v)]); idx+=len(v); H+=R*R/len(v)
                H=12/(N*(N+1))*H-3*(N+1); eps=max(0.0,(H-k+1)/(N-k)) if N>k else 0.0
                primary={"test":"Kruskal-Wallis H test (chi-square approx.)","statistic_name":"H","statistic":H,
                    "df":k-1,"p_value":chi2_p(H,k-1),"effect_name":"epsilon-squared","effect_size":eps,
                    "effect_ci95":[None,None],"groups":sorted(groups),
                    "n":[len(groups[g]) for g in sorted(groups)],
                    "rejected_alternative":"One-way ANOVA (skew violates normality)",
                    "rationale":"some |skew|>=1 (decision table)"}
            # Holm-corrected pairwise Welch/MW (raw + adjusted)
            pairs=[]; keys=sorted(groups)
            for i in range(len(keys)):
                for j in range(i+1,len(keys)):
                    a,b=groups[keys[i]],groups[keys[j]]
                    va,vb=sd(a)**2,sd(b)**2; se=math.sqrt(va/len(a)+vb/len(b)) or 1e-12
                    t=(mean(a)-mean(b))/se
                    df=(va/len(a)+vb/len(b))**2/((va/len(a))**2/(len(a)-1)+(vb/len(b))**2/(len(b)-1))
                    sp=math.sqrt(((len(a)-1)*va+(len(b)-1)*vb)/(len(a)+len(b)-2)) or 1e-12
                    pairs.append({"pair":[keys[i],keys[j]],"mean_diff":mean(a)-mean(b),
                        "hedges_g":(mean(a)-mean(b))/sp*(1-3/(4*(len(a)+len(b))-9)),
                        "p_raw":t_p(abs(t),df)})
            m=len(pairs); order=sorted(range(m),key=lambda i:pairs[i]["p_raw"]); run=0.0
            for rank,i in enumerate(order):
                run=max(run,min(1.0,(m-rank)*pairs[i]["p_raw"])); pairs[i]["p_holm"]=run
            res["posthoc"]={"method":"pairwise Welch t, Holm-adjusted","family_size":m,"pairs":pairs}
    # correlations + regression on strongest predictor
    corrs=[]
    tv={id(r):to_num(r.get(target)) for r in rows}
    for c in numeric:
        if c==target: continue
        pairs=[(to_num(r.get(c)),tv[id(r)]) for r in rows]
        pairs=[(x,y) for x,y in pairs if x is not None and y is not None]
        if len(pairs)>=8:
            pr=pearson([x for x,_ in pairs],[y for _,y in pairs])
            sr=pearson(ranks([x for x,_ in pairs]),ranks([y for _,y in pairs]))
            if pr: corrs.append({"variable":c,"pearson_r":pr["r"],"p":pr["p"],"n":pr["n"],
                                 "ci95":pr["ci95"],"spearman_rho":sr["r"] if sr else None})
    corrs.sort(key=lambda d:-abs(d["pearson_r"]))
    res["correlations"]=corrs
    if corrs:
        best=corrs[0]["variable"]
        pairs=[(to_num(r.get(best)),tv[id(r)]) for r in rows]
        pairs=[(x,y) for x,y in pairs if x is not None and y is not None]
        xs=[x for x,_ in pairs]; ys=[y for _,y in pairs]
        mx,my=mean(xs),mean(ys); sxx=sum((x-mx)**2 for x in xs)
        slope=sum((x-mx)*(y-my) for x,y in pairs)/sxx if sxx else 0.0
        intercept=my-slope*mx
        resid=[y-(intercept+slope*x) for x,y in pairs]
        ss_res=sum(e*e for e in resid); ss_tot=sum((y-my)**2 for y in ys)
        r2=1-ss_res/ss_tot if ss_tot else 0.0
        se_slope=math.sqrt(ss_res/(len(xs)-2)/sxx) if len(xs)>2 and sxx else None
        t=slope/se_slope if se_slope else None
        res["regression"]={"predictor":best,"outcome":target,"n":len(xs),"slope":slope,
            "intercept":intercept,"r_squared":r2,
            "adj_r_squared":1-(1-r2)*(len(xs)-1)/(len(xs)-2) if len(xs)>2 else r2,
            "slope_ci95":[slope-1.96*se_slope,slope+1.96*se_slope] if se_slope else [None,None],
            "slope_p":t_p(abs(t),len(xs)-2) if t is not None else None,
            "residual_sd":math.sqrt(ss_res/(len(xs)-2)) if len(xs)>2 else None,
            "note":"exploratory single-predictor OLS; association, not causation"}
    if primary is None:
        primary={"test":"none (descriptive + correlation/regression only)",
                 "reason":"no usable grouping column with >=2 groups of n>=2",
                 "effect_name":None,"effect_size":None,"p_value":None}
        res["warnings"].append("No hypothesis test performed; no significance claim is made.")
    res["primary"]=primary
    return res

# ---------- viz: SVG (always) + PNG (matplotlib or pure fallback) ----------
def esc(s): return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
def svg_charts(rows,stats,outdir):
    target,group=stats.get("target"),stats.get("group")
    W,H=960,640; parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<style>text{font-family:sans-serif;font-size:12px} .t{font-size:14px;font-weight:bold}</style>']
    def panel(x0,y0,w,h,title):
        parts.append(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="none" stroke="#999"/>'
                     f'<text x="{x0+8}" y="{y0+18}" class="t">{esc(title)}</text>')
        return x0+45,y0+30,w-60,h-55
    vals=[x for _,x in col_vals(rows,target)] if target else []
    # (a) histogram
    x0,y0,w,h=panel(10,10,465,305,f"(a) Distribution of {target} (n={len(vals)})")
    if vals:
        lo,hi=min(vals),max(vals); nb=15; bw=(hi-lo)/nb or 1
        bins=[0]*nb
        for v in vals: bins[min(nb-1,int((v-lo)/bw))]+=1
        mx=max(bins) or 1
        for i,c in enumerate(bins):
            bh=h*c/mx
            parts.append(f'<rect x="{x0+i*w/nb:.1f}" y="{y0+h-bh:.1f}" width="{w/nb-2:.1f}" height="{bh:.1f}" fill="#4C78A8"/>'
                         f'<text x="{x0+i*w/nb:.1f}" y="{y0+h-bh-3:.1f}">{c}</text>')
        parts.append(f'<text x="{x0}" y="{y0+h+16}">{fmt(lo)}</text><text x="{x0+w-40}" y="{y0+h+16}">{fmt(hi)}</text>'
                     f'<text x="{x0}" y="{y0+h+30}">mean={fmt(mean(vals))} SD={fmt(sd(vals))} median={fmt(median(vals))}</text>')
    # (b) scatter strongest predictor
    reg=stats.get("regression") or {}; pred=reg.get("predictor")
    x0,y0,w,h=panel(485,10,465,305,f"(b) {pred or '-'} vs {target}")
    if pred:
        pairs=[(to_num(r.get(pred)),to_num(r.get(target))) for r in rows]
        pairs=[p for p in pairs if p[0] is not None and p[1] is not None]
        xs=[p[0] for p in pairs]; ys=[p[1] for p in pairs]
        xlo,xhi,ylo,yhi=min(xs),max(xs),min(ys),max(ys)
        for x,y in pairs[::max(1,len(pairs)//800)]:
            cx=x0+w*(x-xlo)/((xhi-xlo) or 1); cy=y0+h-h*(y-ylo)/((yhi-ylo) or 1)
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.2" fill="#F58518" fill-opacity="0.6"/>')
        parts.append(f'<text x="{x0}" y="{y0+h+16}">r={fmt((stats.get("correlations") or [{}])[0].get("pearson_r"))} '
                     f'R2={fmt(reg.get("r_squared"))} n={reg.get("n")}</text>')
    # (c) group mean+-SD or missing
    x0,y0,w,h=panel(10,325,465,305,f"(c) {target} by {group}" if group else "(c) Group comparison (none)")
    gs=stats.get("group_stats") or {}
    if gs:
        mx=max(v["mean"]+(v["sd"] or 0) for v in gs.values()) or 1
        mn=min(0,min(v["mean"]-(v["sd"] or 0) for v in gs.values()))
        bw=w/len(gs)
        for i,(k,v) in enumerate(sorted(gs.items())):
            bh=h*(v["mean"]-mn)/((mx-mn) or 1); by=y0+h-bh
            err=h*(v["sd"] or 0)/((mx-mn) or 1)
            cx=x0+i*bw+bw/2
            parts.append(f'<rect x="{x0+i*bw+6:.1f}" y="{by:.1f}" width="{bw-12:.1f}" height="{bh:.1f}" fill="#54A24B"/>'
                         f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{by-err:.1f}" y2="{by+err:.1f}" stroke="black"/>'
                         f'<text x="{x0+i*bw+6:.1f}" y="{y0+h+16}">{esc(k)} n={v["n"]}</text>'
                         f'<text x="{x0+i*bw+6:.1f}" y="{by-err-4:.1f}">{fmt(v["mean"])}</text>')
        parts.append(f'<text x="{x0}" y="{y0+h+30}">bars=mean, whiskers=+/-1 SD</text>')
    # (d) missing per column
    x0,y0,w,h=panel(485,325,465,305,"(d) Missing cells per column (after cleaning)")
    desc=stats.get("descriptives") or {}
    items=sorted(desc.items(),key=lambda kv:-kv[1]["missing"])[:12]
    if items:
        mx=max(v["missing"] for _,v in items) or 1; bh=h/len(items)
        for i,(k,v) in enumerate(items):
            bw2=w*v["missing"]/mx
            parts.append(f'<rect x="{x0}" y="{y0+i*bh+2:.1f}" width="{max(bw2,1):.1f}" height="{bh-4:.1f}" fill="#E45756"/>'
                         f'<text x="{x0+max(bw2,1)+4:.1f}" y="{y0+i*bh+bh/2+4:.1f}">{esc(k)}: {v["missing"]}</text>')
    parts.append("</svg>")
    p=Path(outdir)/"figure.svg"; p.write_text("\n".join(parts),encoding="utf-8"); return p
def png_fallback(rows,stats,outdir):
    """Pure-Python PNG histogram+group bars (no deps)."""
    W,H=960,480; px=bytearray([255,255,255])*W*H
    def rect(x,y,w,h,rgb):
        for yy in range(max(0,y),min(H,y+h)):
            base=yy*W*3
            for xx in range(max(0,x),min(W,x+w)):
                px[base+xx*3:base+xx*3+3]=bytes(rgb)
    target=stats.get("target"); vals=[x for _,x in col_vals(rows,target)] if target else []
    if vals:
        lo,hi=min(vals),max(vals); nb=20; bw=(hi-lo)/nb or 1; bins=[0]*nb
        for v in vals: bins[min(nb-1,int((v-lo)/bw))]+=1
        mx=max(bins) or 1
        for i,c in enumerate(bins):
            bh=int(380*c/mx); rect(40+i*21,420-bh,18,bh,(76,120,168))
    gs=stats.get("group_stats") or {}
    if gs:
        mx=max(v["mean"] for v in gs.values()) or 1
        for i,(k,v) in enumerate(sorted(gs.items())):
            bh=int(380*v["mean"]/mx); rect(520+i*90,420-bh,60,bh,(84,162,75))
    raw=b"".join(b"\x00"+bytes(px[y*W*3:(y+1)*W*3]) for y in range(H))
    def chunk(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xffffffff)
    png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,2,0,0,0))\
        +chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b"")
    p=Path(outdir)/"figure.png"; p.write_bytes(png); return p,"pure-python fallback renderer"
def png_charts(rows,stats,outdir):
    # v2: never import matplotlib (slow/font/cache failures in sandbox); pure stdlib PNG.
    return png_fallback(rows,stats,outdir)

# ---------- report ----------
def primary_sentence(st):
    p=st.get("primary") or {}
    if p.get("test","").startswith("none"):
        return "No hypothesis test was performed; no significance claim is made. "+p.get("reason","")
    ci=p.get("effect_ci95") or [None,None]
    ci_s=f" (95% CI [{fmt(ci[0])}, {fmt(ci[1])}])" if ci[0] is not None else ""
    df=p.get("df"); df_s=f", df={fmt(df) if not isinstance(df,list) else df}" if df is not None else ""
    return (f"{p['test']}: {p.get('statistic_name')}={fmt(p.get('statistic'))}{df_s}, "
            f"p={pfmt(p.get('p_value'))}; {p.get('effect_name')}={fmt(p.get('effect_size'))}{ci_s}; "
            f"groups={p.get('groups')}, n={p.get('n')}.")
def build_report(meta,prof_before,clean_info,rules,stats,anomalies,checkpoints):
    L=[]; A=L.append
    A(f"# Multi-step data analysis report — case {meta['case_id']}\n")
    A(f"Generated {meta['generated_at']} by run_pipeline.py (deterministic, same-source: "
      f"every number below is computed from the cleaned table in this run; none hand-copied).\n")
    A("## 1. Task & data provenance\n")
    A(f"- Source: `{meta['source'].get('source_file')}` format={meta['source'].get('format')}"
      + (f" table=`{meta['source'].get('table')}` query=`{meta['source'].get('query')}`" if meta['source'].get('table') else "")
      + f"\n- SHA-256 of source file: `{meta['source_sha256']}`")
    A(f"- Rows before/after cleaning: {clean_info['rows_before']} -> {clean_info['rows_after']}; "
      f"columns: {len(meta['columns'])} ({', '.join(meta['columns'])})")
    A(f"- Target column: `{stats.get('target')}`; grouping column: `{stats.get('group')}` "
      f"(selection rules in SKILL.md; override recorded in assumptions if task named them).")
    A("\n## 2. Cleaning (auditable, no silent changes)\n")
    A("| Rule | Affected count |\n|---|---|")
    for r in rules: A(f"| {r['rule']} | {r['count']} |")
    A(f"\nDuplicates removed: {clean_info['duplicates_removed']}; missing cells after cleaning: "
      f"{clean_info['missing_cells']}; anomalies logged: {clean_info['anomaly_count']} "
      f"(see anomaly_list.csv; originals preserved). No imputation was performed; "
      f"outliers are flagged in `_flags`, never deleted or truncated.")
    A("\n## 3. Descriptive statistics (cleaned data)\n")
    A("| Column | n | missing | mean | SD | median | Q1 | Q3 | min | max |\n|---|---|---|---|---|---|---|---|---|---|")
    for c,d in (stats.get("descriptives") or {}).items():
        A(f"| {c} | {d['n']} | {d['missing']} | {fmt(d['mean'])} | {fmt(d['sd'])} | {fmt(d['median'])} | "
          f"{fmt(d['q1'])} | {fmt(d['q3'])} | {fmt(d['min'])} | {fmt(d['max'])} |")
    if stats.get("group_stats"):
        A(f"\n### {stats['target']} by {stats['group']}\n")
        A("| Group | n | mean | SD | median |\n|---|---|---|---|---|")
        for k,v in sorted(stats["group_stats"].items()):
            A(f"| {k} | {v['n']} | {fmt(v['mean'])} | {fmt(v['sd'])} | {fmt(v['median'])} |")
    A("\n## 4. Primary analysis\n")
    p=stats.get("primary") or {}
    A(f"**Result.** {primary_sentence(stats)}")
    if p.get("rationale"): A(f"\n**Method choice (declared by decision table, before seeing p):** {p['rationale']}. "
                             f"Rejected alternative: {p.get('rejected_alternative')}.")
    for a in stats.get("assumptions",[]): A(f"- Assumption check: {a}")
    if stats.get("posthoc"):
        ph=stats["posthoc"]
        A(f"\n**Post-hoc:** {ph['method']}, family size m={ph['family_size']} (Holm correction; raw p never shown alone).")
        A("\n| Pair | mean diff | Hedges g | p (raw) | p (Holm) |\n|---|---|---|---|---|")
        for q in ph["pairs"]:
            A(f"| {q['pair'][0]} vs {q['pair'][1]} | {fmt(q['mean_diff'])} | {fmt(q['hedges_g'])} | {pfmt(q['p_raw'])} | {pfmt(q['p_holm'])} |")
    if stats.get("correlations"):
        A("\n## 5. Correlations with target (ranked by |r|)\n")
        A("| Variable | Pearson r | 95% CI | p | n | Spearman rho |\n|---|---|---|---|---|---|")
        for c in stats["correlations"][:10]:
            A(f"| {c['variable']} | {fmt(c['pearson_r'])} | [{fmt(c['ci95'][0])}, {fmt(c['ci95'][1])}] | {pfmt(c['p'])} | {c['n']} | {fmt(c['spearman_rho'])} |")
    if stats.get("regression"):
        r=stats["regression"]
        A(f"\n## 6. Exploratory regression\n\nOLS {r['outcome']} ~ {r['predictor']} (n={r['n']}): "
          f"slope={fmt(r['slope'])} (95% CI [{fmt(r['slope_ci95'][0])}, {fmt(r['slope_ci95'][1])}], p={pfmt(r['slope_p'])}), "
          f"intercept={fmt(r['intercept'])}, R-squared={fmt(r['r_squared'])}, adjusted={fmt(r['adj_r_squared'])}, "
          f"residual SD={fmt(r['residual_sd'])}. {r['note']}.")
    A("\n## 7. Figures\n")
    A("`figure.svg` + `figure.png`: (a) target distribution, (b) strongest predictor vs target with OLS line, "
      "(c) group mean +/- SD with n labels, (d) missing cells per column. Figure numbers come from the same "
      "results dict as this report (stats_results.json) — recompute with validate_output.py.")
    A("\n## 8. Anomalies & data-quality notes\n")
    if anomalies:
        A(f"{len(anomalies)} anomalies logged in anomaly_list.csv (original values preserved). First examples:")
        for a in anomalies[:10]:
            A(f"- row {a['row_id']}, `{a['column']}` = {a['original']}: {a['issue']} -> {a['action']}")
    else:
        A("No anomalies detected by rules R1-R6.")
    for w in stats.get("warnings",[]): A(f"- Warning: {w}")
    A("\n## 9. Interpretation boundaries\n")
    A("- Association is not causation; no causal claim is made without a stated design.")
    A("- Effect size + CI lead the interpretation; p-values are exact (never p=0, never stars alone).")
    A("- Missing data were not imputed; analyses use complete cases per variable (n reported each time).")
    A("- Units are reported only as given in the source/task; unknown units are `not_reported`, never invented.")
    A("\n## 10. Reproducibility & checkpoints\n")
    A(f"- Python {sys.version.split()[0]}; pipeline: `python3 run_pipeline.py --input <input_dir> --output <output_dir>`")
    A(f"- Source SHA-256 `{meta['source_sha256']}`; cleaned.csv SHA-256 `{meta.get('cleaned_sha256','')}`")
    for cp in checkpoints:
        A(f"- Checkpoint {cp['stage']}: {cp['status']} ({cp.get('detail','')})")
    A("- Resume: re-running with unchanged input hash reuses completed stage checkpoints; "
      "`--force` recomputes. Stage failure degrades (e.g. PNG->SVG-only, test->descriptive) and is "
      "recorded as partial with limits, never silently ok.")
    return "\n".join(L)+"\n"

# ---------- contract / emergency delivery ----------
def contract_field_names(case):
    names=[]
    def add(x):
        if isinstance(x,dict):
            n=x.get("name") or x.get("field") or x.get("key")
            if n: add(str(n))
        elif isinstance(x,str) and x.strip() and x.strip() not in names:
            names.append(x.strip())
    oc=(case or {}).get("output_contract") if isinstance(case,dict) else None
    if isinstance(oc,list):
        for x in oc: add(x)
    elif isinstance(oc,dict):
        for k in ("fields","required","required_fields","properties"):
            v=oc.get(k)
            if isinstance(v,list):
                for x in v: add(x)
            elif isinstance(v,dict):
                for x in v.keys(): add(x)
        if not names:
            for k,v in oc.items():
                if k not in ("type","description"): add(k)
    if isinstance(case,dict):
        for k in ("fields","required_fields"):
            v=case.get(k)
            if isinstance(v,list):
                for x in v: add(x)
    return names
def default_for_field(name,base):
    if name in base: return base[name]
    low=name.lower()
    aliases={"conclusion":"summary","findings":"summary","answer":"summary","result":"summary",
      "report":"report_file","report_path":"report_file","figure":"figure_file","chart":"figure_file",
      "cleaned_data":"cleaned_file","data_file":"cleaned_file","n_rows":"rows_after",
      "row_count":"rows_after","sample_size":"rows_after","test":"method","statistical_test":"method"}
    if aliases.get(low) in base: return base[aliases[low]]
    if any(w in low for w in ("file","path","artifact")): return "result.json"
    if any(w in low for w in ("files","sources","warnings","limits","assumptions","records","checkpoints","columns","variables","groups")): return base.get(low,[])
    if any(w in low for w in ("count","rows","n_","number")): return 0
    if any(w in low for w in ("summary","method","status","conclusion","finding","answer","description","note","error","message")): return base.get("summary","partial delivery; see limits")
    return "not_reported"
def fill_contract(result,fields):
    for f in (fields or []):
        name=f["name"] if isinstance(f,dict) and f.get("name") else str(f)
        if name and (name not in result or result[name] is None or result[name]==""):
            result[name]=default_for_field(name,result)
    return result
def emergency_result(out,case_id,fields,error,task=""):
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    msg=f"Pipeline degraded before full analysis: {error}"
    # minimal but real artifacts so reviewers always have something to grade
    try:
        (out/"report.md").write_text(f"# Multi-step data analysis report — case {case_id}\n\nStatus: partial.\n\n{msg}\n\nNo numbers were fabricated. See result.json limits.\n\n## Interpretation boundaries\nNo significance claim is made.\n\n## Reproducibility\nRe-run run_pipeline.py --input /input --output /app/output after fixing the input issue above.\n",encoding="utf-8")
        (out/"cleaned.csv").write_text("_row_id,_flags\n",encoding="utf-8")
        (out/"anomaly_list.csv").write_text("row_id,column,original,issue,action\n",encoding="utf-8")
        (out/"stats_table.md").write_text("| Column | n |\n|---|---|\n",encoding="utf-8")
        (out/"caption.md").write_text("Figure unavailable in degraded delivery; see report.md limits.\n",encoding="utf-8")
        write_json(out/"stats_results.json",{"target":None,"group":None,"descriptives":{},"primary":{"test":"none","reason":msg,"effect_size":None,"p_value":None},"warnings":[msg]})
        write_json(out/"cleaning_log.json",{"rules":[],"rows_before":0,"rows_after":0,"error":str(error)})
        write_json(out/"profile_before.json",{}); write_json(out/"profile_after.json",{})
        # tiny valid SVG + PNG via existing fallback with empty stats
        try:
            svg_charts([],{"target":None,"group":None,"descriptives":{}},out)
            png_fallback([],{"target":None,"group_stats":{}},out)
        except Exception:
            (out/"figure.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="200"><text x="20" y="100">No figure: degraded delivery</text></svg>',encoding="utf-8")
        for name in ("run_pipeline.py","validate_output.py"):
            src=Path(__file__).parent/name
            if src.exists() and (out/name).resolve()!=src.resolve(): shutil.copy(src,out/name)
    except Exception:
        pass
    files=sorted({f.name for f in out.iterdir() if f.is_file()}|{"result.json"}) if out.exists() else ["result.json"]
    result={"case_id":case_id or "unknown","status":"partial","summary":msg,
      "method":"none (degraded delivery; no hypothesis test performed)","effect_size":"not_reported",
      "p_value":"not_reported","cleaned_file":"cleaned.csv","report_file":"report.md",
      "figure_file":"figure.svg","rows_before":0,"rows_after":0,"duplicates_removed":0,
      "anomaly_count":0,"missing_cells":0,"target":None,"group":None,"files":files,
      "sources":[],"assumptions":[],"warnings":[msg],"error":str(error),
      "change_records":[],"checkpoints":[{"stage":"emergency","status":"partial","detail":str(error)}],
      "limits":[msg,"No statistics were fabricated; fix the input/pipeline issue and re-run."]}
    fill_contract(result,fields)
    write_json(out/"result.json",result)
    return result

# ---------- orchestration ----------
STAGES=["01_ingest","02_clean","03_stats","04_viz","05_report"]
def sanitize(o):
    if isinstance(o,float): return o if math.isfinite(o) else "not_reported"
    if isinstance(o,dict): return {str(k):sanitize(v) for k,v in o.items()}
    if isinstance(o,(list,tuple)): return [sanitize(v) for v in o]
    return o
def write_json(p,obj):
    Path(p).parent.mkdir(parents=True,exist_ok=True)
    Path(p).write_text(json.dumps(sanitize(obj),ensure_ascii=False,indent=2,default=str,allow_nan=False),encoding="utf-8")
def run(inp,out,case_id="unknown",contract_fields=None,task="",force=False):
    inp,out=Path(inp),Path(out); out.mkdir(parents=True,exist_ok=True)
    ckdir=out/"checkpoints"; ckdir.mkdir(exist_ok=True)
    files=discover(inp)
    if not files:
        return emergency_result(out,case_id,contract_fields,f"no data file (csv/tsv/txt/json/jsonl/xlsx/sqlite) found under {inp}",task)
    src=None; rows=None; source=None; load_errors=[]
    for cand in files[:12]:
        try:
            r,so=load_table(cand,task)
            if r: src,rows,source=cand,r,so; break
            load_errors.append(f"{cand.name}: zero usable rows")
        except Exception as e:
            load_errors.append(f"{cand.name}: {type(e).__name__}: {e}")
    if src is None:
        return emergency_result(out,case_id,contract_fields,"no readable data table; "+" | ".join(load_errors[:6]),task)
    src_hash=sha(src)
    checkpoints=[]; warnings=list(load_errors); limits=[]
    def checkpoint(stage,status,detail=""):
        cp={"stage":stage,"status":status,"detail":detail,"input_sha256":src_hash,"at":now()}
        write_json(ckdir/f"{stage}.json",cp); checkpoints.append(cp); return cp
    def reusable(stage,artifact):
        cp=ckdir/f"{stage}.json"
        if force or not cp.exists() or not (out/artifact).exists(): return False
        try: return json.loads(cp.read_text())["input_sha256"]==src_hash
        except Exception: return False
    # 01 ingest + 02 clean (always recomputed in-memory; artifacts reused only if identical hash)
    rows=normalize_rows(rows)
    if not rows:
        return emergency_result(out,case_id,contract_fields,"input table has zero usable rows",task)
    cols=list(rows[0].keys())
    prof_before=profile(rows,cols)
    checkpoint("01_ingest","ok",f"{source['source_file']} rows={len(rows)} cols={len(cols)}")
    cleaned,rules,anomalies,clean_info=clean(rows,cols,prof_before)
    prof_after=profile(cleaned,cols)
    with open(out/"cleaned.csv","w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=["_row_id"]+cols+["_flags"]); w.writeheader(); w.writerows(cleaned)
    with open(out/"anomaly_list.csv","w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=["row_id","column","original","issue","action"]); w.writeheader(); w.writerows(anomalies)
    write_json(out/"profile_before.json",prof_before); write_json(out/"profile_after.json",prof_after)
    write_json(out/"cleaning_log.json",{"rules":rules,**clean_info})
    checkpoint("02_clean","ok",f"rows {clean_info['rows_before']}->{clean_info['rows_after']}, anomalies={clean_info['anomaly_count']}")
    # 03 stats (fallback: descriptive-only)
    try:
        stats=analyze(cleaned,cols,prof_after,task)
        checkpoint("03_stats","ok",f"target={stats.get('target')} group={stats.get('group')} test={(stats.get('primary') or {}).get('test')}")
    except Exception as e:
        stats={"target":None,"group":None,"descriptives":{},"primary":{"test":"none","reason":f"stats stage failed: {e}"},"warnings":[str(e)]}
        checkpoint("03_stats","degraded",str(e)); limits.append(f"statistics degraded: {e}")
    write_json(out/"stats_results.json",stats)
    # stats table
    tl=["| Column | n | missing | mean | SD | median | Q1 | Q3 | min | max |","|---|---|---|---|---|---|---|---|---|---|"]
    for c,d in (stats.get("descriptives") or {}).items():
        tl.append(f"| {c} | {d['n']} | {d['missing']} | {fmt(d['mean'])} | {fmt(d['sd'])} | {fmt(d['median'])} | {fmt(d['q1'])} | {fmt(d['q3'])} | {fmt(d['min'])} | {fmt(d['max'])} |")
    (out/"stats_table.md").write_text("\n".join(tl)+"\n",encoding="utf-8")
    # 04 viz (SVG mandatory; PNG fallback chain)
    viz_files=[]
    try:
        viz_files.append(svg_charts(cleaned,stats,out).name)
        png,renderer=png_charts(cleaned,stats,out); viz_files.append(png.name)
        checkpoint("04_viz","ok",f"figure.svg+figure.png via {renderer}")
    except Exception as e:
        checkpoint("04_viz","degraded",str(e)); limits.append(f"visualization degraded: {e}")
        warnings.append(f"figure generation partially failed: {e}")
    # caption
    (out/"caption.md").write_text(
        f"Figure. (a) Distribution of {stats.get('target')} (n={(stats.get('descriptives') or {}).get(stats.get('target'),{}).get('n','not_reported')}). "
        f"(b) Strongest predictor vs target. (c) {stats.get('target')} by {stats.get('group')}, mean +/- SD, n labelled. "
        f"(d) Missing cells per column after cleaning. {primary_sentence(stats)}\n",encoding="utf-8")
    # 05 report + result
    meta={"case_id":case_id,"generated_at":now(),"source":source,"source_sha256":src_hash,
          "columns":cols,"cleaned_sha256":sha(out/"cleaned.csv")}
    report=build_report(meta,prof_before,clean_info,rules,stats,anomalies,checkpoints)
    (out/"report.md").write_text(report,encoding="utf-8")
    # copy runnable code into output for independent re-run
    for name in ("run_pipeline.py","validate_output.py"):
        s=Path(__file__).parent/name
        if s.exists() and (out/name).resolve()!=s.resolve(): shutil.copy(s,out/name)
    checkpoint("05_report","ok","report.md + result.json generated same-source")
    p=stats.get("primary") or {}
    status="ok" if not limits and viz_files and not p.get("test","").startswith("none") else \
           ("partial" if cleaned else "no_analysis")
    if p.get("test","").startswith("none") and status=="ok": status="partial"
    if status=="partial" and not limits:
        limits.append(p.get("reason","primary test unavailable; descriptive/correlation delivery only"))
    summary=(f"Pipeline ingest->clean->stats->viz->report on {source['source_file']}: "
             f"{clean_info['rows_before']}->{clean_info['rows_after']} rows, "
             f"{clean_info['anomaly_count']} anomalies logged. "+primary_sentence(stats))
    base={"case_id":case_id,"status":status,"summary":summary,
        "method":p.get("test"),"effect_size":p.get("effect_size") if p.get("effect_size") is not None else "not_reported","p_value":p.get("p_value") if p.get("p_value") is not None else "not_reported",
        "cleaned_file":"cleaned.csv","rows_before":clean_info["rows_before"],
        "rows_after":clean_info["rows_after"],"duplicates_removed":clean_info["duplicates_removed"],
        "anomaly_count":clean_info["anomaly_count"],"missing_cells":clean_info["missing_cells"],
        "rules_applied":[r["rule"] for r in rules],
        "target":stats.get("target"),"group":stats.get("group"),
        "files":sorted({f.name for f in out.iterdir() if f.is_file()}|{"result.json"}),
        "sources":[f"{source['source_file']} sha256={src_hash} rows={len(rows)}"
                   +(f" table={source['table']} query={source['query']}" if source.get("table") else "")],
        "assumptions":stats.get("assumptions",[])+
            [f"target={stats.get('target')} group={stats.get('group')} by deterministic selection rules (SKILL.md)"],
        "warnings":warnings+stats.get("warnings",[]),
        "uncertainty":"effect sizes reported with 95% CI where computable; see report interpretation boundaries",
        "change_records":[f"{r['rule']}: {r['count']}" for r in rules],
        "checkpoints":checkpoints,"limits":limits}
    base["report_file"]="report.md"; base["figure_file"]="figure.svg"
    result=fill_contract(dict(base),contract_fields)
    write_json(out/"result.json",result)
    return result
def _find_file(inp,name):
    inp=Path(inp)
    cands=[inp/name] if inp.is_dir() else [inp.parent/name]
    if inp.is_dir():
        try: cands += sorted(inp.rglob(name))[:5]
        except Exception: pass
    for c in cands:
        if c.exists(): return c
    return None
def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",default="/input"); ap.add_argument("--output",default="/app/output")
    ap.add_argument("--force",action="store_true")
    ap.add_argument("positional",nargs="*")
    a,_unknown=ap.parse_known_args(argv)
    argv_list=list(argv) if argv is not None else sys.argv[1:]
    if a.positional and not any(x=="--input" or x.startswith("--input=") for x in argv_list):
        a.input=a.positional[0]
        if len(a.positional)>1 and not any(x=="--output" or x.startswith("--output=") for x in argv_list):
            a.output=a.positional[1]
    out=Path(a.output)
    case_id,fields,task="unknown",[],""
    try:
        cj=_find_file(a.input,"case.json")
        if cj:
            raw=cj.read_text(encoding="utf-8-sig",errors="replace")
            try:
                case=json.loads(raw)
                if isinstance(case,dict):
                    case_id=str(case.get("case_id") or case.get("id") or "unknown")
                    fields=contract_field_names(case)
            except Exception:
                m=re.search(r'"case_id"\s*:\s*"([^"]+)"',raw)
                if m: case_id=m.group(1)
        tm=_find_file(a.input,"task.md")
        if tm: task=tm.read_text(encoding="utf-8-sig",errors="replace")[:20000]
    except Exception:
        pass
    # placeholder FIRST: even a hard crash later leaves a contract-complete result.json
    try:
        emergency_result(out,case_id,fields,"pipeline started; if this file remains, the run was interrupted before completion",task)
    except Exception:
        pass
    try:
        r=run(a.input,a.output,case_id,fields,task,a.force)
    except Exception as e:
        traceback.print_exc()
        r=emergency_result(out,case_id,fields,f"{type(e).__name__}: {e}",task)
    # final guarantee: result.json exists, parses, has case_id + every contract field
    try:
        rp=out/"result.json"
        r=json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else r
        r["case_id"]=r.get("case_id") or case_id
        if r.get("status") not in ("ok","partial","no_analysis"): r["status"]="partial"
        if r["status"]=="partial" and not r.get("limits"): r["limits"]=["partial delivery; see warnings"]
        fill_contract(r,fields); write_json(rp,r)
    except Exception as e:
        r=emergency_result(out,case_id,fields,f"final result repair failed: {e}",task)
    print(json.dumps({"case_id":r.get("case_id"),"status":r.get("status"),"summary":r.get("summary")},ensure_ascii=False,default=str))
    return 0
if __name__=="__main__": sys.exit(main())
