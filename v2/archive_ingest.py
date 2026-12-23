"""Convert approved archive schemas to candidate-only JSONL. Originals are read-only."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

def source(path):
    conn=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    conn.row_factory=sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn

def signature(conn):
    tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "events" in tables:
        names={r["name"] for r in conn.execute("PRAGMA table_info(events)")}
        if {"id","platform","account","event_type","year","month","content","direction","counterparty","source_record","source_file","display_time","title","attribution"}<=names:return "lifetime"
    if "chat_records" in tables:
        names={r["name"] for r in conn.execute("PRAGMA table_info(chat_records)")}
        if {"account","conversation","source_index","Created","Media Type","Content","IsSender"}<=names:return "snapchat"
    raise ValueError("Unsupported archive schema. Expected Lifetime_Master.sqlite or current Snapchat catalog.")

def record(title,text,source_id,origin,category,date="",attribution="verified_export_aggregate"):
    return dict(title=title,text=text,source_id=source_id,source=origin,category=category,date=date,attribution=attribution,reviewed=False)

def aggregate(conn, kind, label):
    """One chronological overview per account/platform/year, no original message text."""
    if kind=="lifetime":
        sql="""SELECT platform,account,coalesce(nullif(year,''),'undated') AS yr,event_type,
               coalesce(nullif(month,''),'undated') AS mo,count(*) AS n
               FROM events GROUP BY 1,2,3,4,5 ORDER BY 1,2,3,4,5"""
    else:
        sql="""SELECT 'Snapchat' AS platform,account,
               coalesce(substr("Created",1,4),'undated') AS yr,
               CASE WHEN "IsSender"=1 THEN 'Outgoing chat record' ELSE 'Received chat record' END AS event_type,
               coalesce(substr("Created",1,7),'undated') AS mo,count(*) AS n
               FROM chat_records GROUP BY 1,2,3,4,5 ORDER BY 1,2,3,4,5"""
    groups=defaultdict(lambda:defaultdict(list))
    for row in conn.execute(sql):
        groups[(row["platform"],row["account"],row["yr"])][row["event_type"]].append((row["mo"],row["n"]))
    for (platform,account,year),types in groups.items():
        lines=[f"{platform} / account {account} / recorded year {year}. This is an exported-record count, not a complete history. Account-level activity may be shared; do not infer identity or authorship."]
        for event,values in types.items():
            lines.append(f"{event}: {sum(n for _,n in values):,} retained records. Monthly counts: "+", ".join(f"{mo}: {n:,}" for mo,n in values)+".")
        sid=hashlib.sha256(json.dumps([label,platform,account,year],ensure_ascii=False).encode()).hexdigest()[:32]
        yield record(f"{platform} – {account} – {year} archive summary","\n".join(lines),"aggregate:"+sid,
                     f"{label}; grouped by platform/account/year/event type/month","archive_timeline",year)

def outgoing(conn,kind,label,platform,account,contact,limit,after):
    # Only confirmed outgoing message rows, and only after an explicit scope.
    # Never include login, billing, mail, security or other account metadata.
    if kind=="lifetime":
        if platform not in ("Discord","Snapchat"):raise ValueError("Only Discord and Snapchat outgoing messages are supported.")
        typ="Outgoing message" if platform=="Discord" else "Chat record"
        sql="""SELECT id AS rid,account,counterparty AS contact,display_time AS dt,content AS text,source_file,source_record,attribution
            FROM events WHERE platform=? AND account=? AND event_type=?
            AND (?='Discord' OR lower(direction) IN ('sent','outgoing'))
            AND (? IS NULL OR counterparty=?) AND id>? AND length(trim(content))>0
            ORDER BY id LIMIT ?"""
        rows=conn.execute(sql,(platform,account,typ,platform,contact,contact,after,limit))
    else:
        if platform!="Snapchat":raise ValueError("Current Snapchat catalog requires --platform Snapchat.")
        rows=conn.execute("""SELECT rowid AS rid,account,conversation AS contact,"Created" AS dt,"Content" AS text,
            'chat_records' AS source_file,source_index AS source_record,'owner_outgoing_from_export' AS attribution
            FROM chat_records WHERE account=? AND "IsSender"=1 AND "Media Type"='TEXT'
            AND (? IS NULL OR conversation=?) AND rowid>? AND length(trim("Content"))>0
            ORDER BY rowid LIMIT ?""",(account,contact,contact,after,limit))
    for row in rows:
        # Role, account and source are retained. Message text remains unapproved.
        rid=row["rid"]
        yield record(f"{platform} outgoing message — {row['account']} — {row['contact'] or 'unknown conversation'}",
                     str(row["text"]),f"{label}:outgoing:{rid}",
                     f"{label} | {row['source_file']} | source record {row['source_record']} | row {rid}",
                     "outgoing_message",str(row["dt"] or ""),str(row["attribution"] or "owner_outgoing_from_export"))

def main(argv=None):
    p=argparse.ArgumentParser(description="Offline archive candidate exporter (not a fine-tuning dataset)")
    p.add_argument("archive",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--outgoing",action="store_true",help="Explicitly extract outgoing message text only; remains candidate-only.")
    p.add_argument("--platform");p.add_argument("--account");p.add_argument("--contact")
    p.add_argument("--limit",type=int,default=1000);p.add_argument("--after",type=int,default=0)
    a=p.parse_args(argv);os.umask(0o077)
    try:
        if a.outgoing and (not a.platform or not a.account or not 1<=a.limit<=50000 or a.after<0):
            raise ValueError("Outgoing export requires --platform, --account and limit 1–50000.")
        if a.archive.resolve()==a.output.resolve():raise ValueError("Output must not be the archive.")
        # Exclusive new file; don't silently overwrite existing private data.
        with source(a.archive) as conn:
            kind=signature(conn);label=a.archive.name
            rows=outgoing(conn,kind,label,a.platform,a.account,a.contact,a.limit,a.after) if a.outgoing else aggregate(conn,kind,label)
            count=0
            fd=os.open(a.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            try:
                with os.fdopen(fd,"w",encoding="utf-8") as f:
                    for row in rows:f.write(json.dumps(row,ensure_ascii=True)+"\n");count+=1
            except BaseException:
                a.output.unlink(missing_ok=True);raise
        print(f"Exported {count} candidate records. No archive modifications, cloud calls or automatic approval.")
        return 0
    except (ValueError,sqlite3.Error,OSError) as e:
        print(f"Error: {e}",file=sys.stderr);return 1
if __name__=="__main__":sys.exit(main())
