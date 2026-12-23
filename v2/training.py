"""Review assistant-style examples and export a local supervised dataset.
No memory DB access, network access, training, or publication occurs here.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import sys

MAX_TEXT=12000
SYSTEM=("You are Mockingjay, a friendly and candid personal assistant. "
        "Help the owner reason, learn and act independently. Distinguish facts from "
        "interpretations; do not invent memories, claim unperformed actions or expose private information.")

def load(path):
    rows=[]; seen=set()
    with Path(path).open(encoding="utf-8-sig") as f:
        for n,line in enumerate(f,1):
            if not line.strip():continue
            try:r=json.loads(line)
            except ValueError:raise ValueError(f"Invalid JSON on line {n}") from None
            if not isinstance(r,dict):raise ValueError(f"Record {n} must be an object")
            for field in ("id","group","prompt","answer"):
                if not isinstance(r.get(field),str) or not r[field].strip() or len(r[field])>MAX_TEXT:
                    raise ValueError(f"Missing/invalid {field} on line {n}")
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", r["id"]):raise ValueError("Invalid example ID.")
            if len(r["group"])>120:raise ValueError("Group label too long.")
            if type(r.get("reviewed")) is not bool:raise ValueError("reviewed must be explicitly true or false.")
            if r["id"] in seen:raise ValueError("Duplicate example ID: "+r["id"])
            seen.add(r["id"]);rows.append(r)
    return rows

def review_copy(rows,ids):
    known={r["id"] for r in rows}
    if not ids or not set(ids)<=known:raise ValueError("Provide only valid, explicitly reviewed IDs.")
    return [dict(r,reviewed=True) if r["id"] in ids else r for r in rows]

def split(rows,seed="mockingjay-v1"):
    groups=defaultdict(list);seen={}
    for r in rows:
        if not r["reviewed"]:continue
        # Do not train on duplicate question/answer pairs.
        key=" ".join(r["prompt"].split()).casefold()
        answer=" ".join(r["answer"].split())
        if key in seen:
            if seen[key]!=answer:raise ValueError("Conflicting reviewed answers for the same normalized prompt.")
            continue
        seen[key]=answer;groups[r["group"]].append(r)
    if len(groups)<5:raise ValueError("Review examples across at least 5 topic groups before exporting.")
    order=sorted(groups,key=lambda g:hashlib.sha256((seed+"\0"+g).encode()).digest())
    eval_groups=set(order[:max(1,round(len(order)*.2))])
    train=[];evaluation=[]
    for group,items in groups.items():
        for r in items:
            # Prompt/completion format: loss can be limited to the assistant target.
            item={"prompt":[{"role":"system","content":SYSTEM},{"role":"user","content":r["prompt"]}],
                  "completion":[{"role":"assistant","content":r["answer"]}]}
            (evaluation if group in eval_groups else train).append(item)
    return train,evaluation,sorted(eval_groups)

def write_new(path,rows):
    path=Path(path)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            for row in rows:f.write(json.dumps(row,ensure_ascii=True)+"\n")
    except BaseException:
        path.unlink(missing_ok=True);raise

def export(rows,out):
    train,eval_,groups=split(rows)
    out=Path(out)
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    write_new(out/"train.jsonl",train);write_new(out/"eval.jsonl",eval_)
    manifest={"train":len(train),"eval":len(eval_),"excluded_unreviewed":sum(not r["reviewed"] for r in rows),
              "split":"topic-group holdout","held_out_groups":groups,
              "warning":"Starter dataset only; small datasets do not establish meaningful fine-tuning. Never publish private examples or adapters."}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    os.chmod(out/"manifest.json",0o600)
    return manifest

def main(argv=None):
    p=argparse.ArgumentParser(description="Mockingjay reviewed training examples")
    sub=p.add_subparsers(dest="command",required=True)
    check=sub.add_parser("inspect");check.add_argument("file",type=Path);check.add_argument("--show",action="store_true")
    ap=sub.add_parser("approve");ap.add_argument("file",type=Path);ap.add_argument("output",type=Path);ap.add_argument("--ids",nargs="+",required=True)
    ex=sub.add_parser("export");ex.add_argument("file",type=Path);ex.add_argument("output",type=Path)
    a=p.parse_args(argv);os.umask(0o077)
    try:
        rows=load(a.file)
        if a.command=="inspect":
            for r in rows:
                print(r["id"],r["group"],"approved" if r["reviewed"] else "candidate")
                if a.show:print("Question:",r["prompt"],"\nTarget:",r["answer"],"\n")
            print(f"{len(rows)} examples; {sum(r['reviewed'] for r in rows)} reviewed.")
        elif a.command=="approve":write_new(a.output,review_copy(rows,a.ids));print("Created new reviewed copy; source untouched.")
        elif a.command=="export":print(json.dumps(export(rows,a.output),indent=2))
        return 0
    except (ValueError,OSError) as e:print(f"Error: {e}",file=sys.stderr);return 1
if __name__=="__main__":sys.exit(main())
