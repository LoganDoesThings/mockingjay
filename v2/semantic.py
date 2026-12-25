"""Optional local embedding index; candidate memories are never embedded."""
import json
import math
import os
import struct
import sqlite3

DEFAULT_MODEL = "embeddinggemma:300m"
MAX_INDEX = 20000

def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS memory_vector(
        id TEXT NOT NULL, model TEXT NOT NULL, dim INTEGER NOT NULL, embedding BLOB NOT NULL,
        PRIMARY KEY(id,model))""")

def vector(values):
    if not isinstance(values,list) or not 1 <= len(values) <= 4096:
        raise RuntimeError("Invalid embedding dimension.")
    if any(not isinstance(x,(int,float)) or isinstance(x,bool) or not math.isfinite(x) for x in values):
        raise RuntimeError("Invalid embedding values.")
    norm=math.sqrt(sum(x*x for x in values))
    if norm<=0 or not math.isfinite(norm): raise RuntimeError("Invalid embedding norm.")
    return [x/norm for x in values]

def embed(inputs, transport=None):
    from mockingjay import post,local_url
    transport=transport or post
    model=os.environ.get("MOCKINGJAY_EMBED_MODEL",DEFAULT_MODEL)
    result=transport(local_url().removesuffix("/api/chat")+"/api/embed",{"model":model,"input":inputs})
    elems=result.get("embeddings")
    if not isinstance(elems,list) or len(elems)!=len(inputs):raise RuntimeError("Embedding response count mismatch.")
    vs=[vector(e) for e in elems]
    if len({len(v) for v in vs})!=1:raise RuntimeError("Embedding response has inconsistent dimensions.")
    return vs

def index(db, limit=200, category=None, transport=None):
    setup(db)
    model=os.environ.get("MOCKINGJAY_EMBED_MODEL",DEFAULT_MODEL)
    existing=db.execute("SELECT count(*) FROM memory_vector WHERE model=?",(model,)).fetchone()[0]
    remaining=max(0,MAX_INDEX-existing)
    if not remaining:return 0
    rows=db.execute("""SELECT m.id,m.title,m.text FROM memory m
        LEFT JOIN memory_vector v ON m.id=v.id AND v.model=?
        WHERE m.reviewed=1 AND v.id IS NULL AND (? IS NULL OR m.category=?)
        ORDER BY m.id LIMIT ?""",(model,category,category,min(max(1,limit),remaining))).fetchall()
    done=0
    for i in range(0,len(rows),12):
        batch=rows[i:i+12]
        vectors=embed([r["title"]+"\n"+r["text"] for r in batch],transport)
        for row,v in zip(batch,vectors):
            db.execute("INSERT OR REPLACE INTO memory_vector VALUES(?,?,?,?)",(row["id"],model,len(v),struct.pack("<"+"f"*len(v),*v)))
            done+=1
    return done

def vec_scores(db, model, q, limit):
    """Optional native cosine function over the existing reviewed-only BLOBs."""
    try:
        db.execute("SELECT vec_version()")
    except sqlite3.OperationalError:
        import sqlite_vec
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
    packed=struct.pack("<"+"f"*len(q),*q)
    return [(row["score"],row["id"]) for row in db.execute("""
        SELECT id,score FROM (
            SELECT v.id,1.0-vec_distance_cosine(v.embedding,?) AS score
            FROM memory_vector v JOIN memory m ON v.id=m.id
            WHERE v.model=? AND v.dim=? AND length(v.embedding)=? AND m.reviewed=1
            LIMIT ?
        ) WHERE score>=0.35 ORDER BY score DESC,id DESC LIMIT ?
    """,(packed,model,len(q),len(packed),MAX_INDEX,limit))]


def retrieve(db,prompt,limit=6,transport=None):
    setup(db)
    model=os.environ.get("MOCKINGJAY_EMBED_MODEL",DEFAULT_MODEL)
    exists=db.execute("""SELECT 1 FROM memory_vector v JOIN memory m ON v.id=m.id
                      WHERE v.model=? AND m.reviewed=1 LIMIT 1""",(model,)).fetchone()
    if not exists:return []
    q=embed([prompt[:6000]],transport)[0]
    if os.environ.get("MOCKINGJAY_VECTOR_BACKEND")=="sqlite-vec":
        try:
            scores=vec_scores(db,model,q,limit)
            return [dict(db.execute("SELECT * FROM memory WHERE id=? AND reviewed=1",(mid,)).fetchone())
                    for _,mid in scores]
        except (ImportError,sqlite3.Error,RuntimeError,ValueError,OSError,AttributeError):
            # Native extension is optional; keep the same local Python fallback.
            pass
    scores=[]
    for row in db.execute("""SELECT v.id,v.embedding FROM memory_vector v JOIN memory m ON v.id=m.id
        WHERE v.model=? AND v.dim=? AND m.reviewed=1 LIMIT ?""",(model,len(q),MAX_INDEX)):
        if len(row["embedding"])!=4*len(q):continue
        v=struct.unpack("<"+"f"*len(q),row["embedding"])
        score=sum(a*b for a,b in zip(q,v))
        if math.isfinite(score) and score>=0.35:scores.append((score,row["id"]))
    return [dict(db.execute("SELECT * FROM memory WHERE id=?",(mid,)).fetchone())
            for _,mid in sorted(scores,reverse=True)[:limit]]

def hybrid(db,prompt,limit=6,transport=None):
    from mockingjay import search
    lexical=search(db,prompt,limit)
    if os.environ.get("MOCKINGJAY_SEMANTIC")!="1":return lexical
    try:semantic=retrieve(db,prompt,limit,transport)
    except (RuntimeError,ValueError,OSError):
        # Do not abandon lexical retrieval if the optional model is absent.
        return lexical
    scores={}; rows={}
    for group in (lexical,semantic):
        for rank,row in enumerate(group,1):
            rows[row["id"]]=row
            scores[row["id"]]=scores.get(row["id"],0)+1/(60+rank)
    return [rows[mid] for mid in sorted(scores,key=lambda mid:(-scores[mid],mid))[:limit]]
