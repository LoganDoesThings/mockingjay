"""Single-user Mockingjay UI: loopback only, same-origin JSON requests."""
import hmac
import json
import os
from pathlib import Path
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mockingjay import (add_record,approve_source,cloud_answer,connect,data_dir,
                        local_answer,now,remove_source,search)

WEB=Path(__file__).resolve().parent/"web"

def status(db):
    rows=[dict(r) for r in db.execute("""SELECT category,count(DISTINCT source_id) AS sources,
                      count(*) AS chunks,sum(reviewed) AS reviewed
                      FROM memory GROUP BY category ORDER BY category""")]
    total=db.execute("SELECT count(DISTINCT source_id),count(*),coalesce(sum(reviewed),0) FROM memory").fetchone()
    model=os.environ.get("MOCKINGJAY_EMBED_MODEL","embeddinggemma:300m")
    indexed=db.execute("SELECT count(*) FROM memory_vector v JOIN memory m ON v.id=m.id WHERE v.model=? AND m.reviewed=1",(model,)).fetchone()[0]
    return {"model":os.environ.get("MOCKINGJAY_MODEL","qwen3:4b-instruct"),"sources":total[0],"chunks":total[1],
        "reviewed":total[2],"indexed":indexed,"categories":rows,
        "semantic":os.environ.get("MOCKINGJAY_SEMANTIC")=="1",
        "search_configured":bool(os.environ.get("MOCKINGJAY_SEARCH_URL")),
        "cloud_configured":all(os.environ.get(k) for k in ["MOCKINGJAY_CLOUD_MODEL","MOCKINGJAY_CLOUD_URL","MOCKINGJAY_CLOUD_KEY"])}

def source_list(db,query="",offset=0,candidates=False):
    # Source catalog includes title and provenance; private text is returned on demand.
    match="%"+query.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
    return [dict(r) for r in db.execute("""SELECT source_id,min(title) AS title,min(category) AS category,
              min(date) AS date,min(source) AS source,min(attribution) AS attribution,
              count(*) AS chunks, sum(reviewed) AS approved
              FROM memory WHERE (?='' OR title LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\')
              GROUP BY source_id HAVING (?=0 OR sum(reviewed)<count(*))
              ORDER BY min(date) DESC,min(title),source_id LIMIT 30 OFFSET ?""",
        (query,match,match,int(candidates),offset))]

def make_handler(db_path,token,port,local_fn=local_answer,cloud_fn=cloud_answer):
    expected=f"127.0.0.1:{port}"
    class Handler(BaseHTTPRequestHandler):
        server_version="MockingjayLocal"
        def log_message(self,*args):pass # never log prompts, searches, source paths or tokens
        def send_response_headers(self,ctype,length,status_code):
            self.send_response(status_code)
            self.send_header("Content-Type",ctype)
            self.send_header("Content-Length",str(length))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
        def respond(self,data,code=200):
            raw=json.dumps(data,ensure_ascii=False).encode("utf-8")
            self.send_response_headers("application/json; charset=utf-8",len(raw),code)
            self.wfile.write(raw)
        def valid_host(self):
            if self.headers.get("Host")!=expected:
                self.respond({"error":"Invalid host."},403);return False
            return True
        def valid_api(self):
            if not self.valid_host():return False
            origin=self.headers.get("Origin")
            if origin and origin!="http://"+expected:
                self.respond({"error":"Cross-origin request refused."},403);return False
            if not hmac.compare_digest(self.headers.get("X-Mockingjay-Token",""),token):
                self.respond({"error":"Invalid local session token. Reload the app."},403);return False
            return True
        def do_GET(self):
            if not self.valid_host():return
            files={"/":"index.html","/app.js":"app.js","/style.css":"style.css"}
            if self.path not in files:self.respond({"error":"Not found."},404);return
            name=files[self.path];raw=(WEB/name).read_bytes()
            if name=="index.html":raw=raw.replace(b"__SESSION_TOKEN__",token.encode("ascii"))
            ct={"index.html":"text/html; charset=utf-8","app.js":"application/javascript; charset=utf-8","style.css":"text/css; charset=utf-8"}[name]
            self.send_response_headers(ct,len(raw),200);self.wfile.write(raw)
        def do_POST(self):
            if not self.valid_api():return
            try:
                if self.headers.get("Content-Type","").split(";")[0]!="application/json":raise ValueError("Expected application/json.")
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=65536:raise ValueError("Request size invalid (64 KiB maximum).")
                payload=json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):raise ValueError("Expected JSON object.")
                def field(k,maxlen=6000,required=True):
                    s=payload.get(k,"")
                    if not isinstance(s,str) or len(s)>maxlen or (required and not s.strip()):raise ValueError("Invalid "+k+".")
                    return s.strip()
                # Cloud route deliberately never opens SQLite.
                if self.path=="/api/cloud":
                    if payload.get("confirmed") is not True:raise ValueError("Confirm the cloud request first.")
                    self.respond({"answer":cloud_fn(field("prompt"),confirmed=True),"sources":[],"mode":"cloud"});return
                if self.path=="/api/research":
                    from research import web_search
                    if payload.get("confirmed") is not True:raise ValueError("Confirm the search first.")
                    self.respond({"rows":web_search(field("query",500),confirmed=True)});return
                with connect(db_path) as db:
                    if self.path=="/api/status":out=status(db)
                    elif self.path=="/api/chat":
                        history=payload.get("history",[])
                        if not isinstance(history,list) or len(history)>6:raise ValueError("Invalid chat history.")
                        for item in history:
                            if not isinstance(item,dict) or item.get("role") not in ("user","assistant") or not isinstance(item.get("content"),str) or len(item["content"])>6000:raise ValueError("Invalid chat history.")
                        answer,refs=local_fn(db,field("prompt"),history)
                        out={"answer":answer,"sources":[{k:r[k] for k in ("id","title","date","source","attribution")} for r in refs],"mode":"local"}
                    elif self.path=="/api/search":
                        rows=search(db,field("query",500),30,payload.get("candidates") is True,payload.get("candidates") is True)
                        out={"rows":rows}
                    elif self.path=="/api/sources":
                        offset=payload.get("offset",0)
                        if not isinstance(offset,int) or not 0<=offset<=1000000:raise ValueError("Invalid offset.")
                        out={"rows":source_list(db,field("query",300,False),offset,payload.get("candidates") is True)}
                    elif self.path=="/api/source":
                        sid=field("source_id",2000);offset=payload.get("offset",0)
                        if not isinstance(offset,int) or not 0<=offset<=1000000:raise ValueError("Invalid offset.")
                        out={"rows":[dict(r) for r in db.execute("SELECT * FROM memory WHERE source_id=? ORDER BY rowid LIMIT 30 OFFSET ?",(sid,offset))]}
                    elif self.path=="/api/approve":
                        if payload.get("confirmed") is not True:raise ValueError("Confirm approval first.")
                        n=approve_source(db,field("source_id",2000));out={"changed":n}
                    elif self.path=="/api/forget":
                        if payload.get("confirmed") is not True:raise ValueError("Confirm deletion first.")
                        out={"changed":remove_source(db,field("source_id",2000))}
                    elif self.path=="/api/remember":
                        n=add_record(db,dict(title=field("title",400),text=field("text",15000),category="owner-confirmed",
                                     attribution="owner-confirmed",date=now(),source="owner entry"),True)
                        out={"changed":n}
                    else:self.respond({"error":"Not found."},404);return
                self.respond(out)
            except (ValueError,RuntimeError,json.JSONDecodeError) as exc:self.respond({"error":str(exc)},400)
            except Exception:self.respond({"error":"Local operation failed. Check application configuration."},500)
    return Handler

def serve(port=8765):
    if not 1024<=port<=65535:raise ValueError("Choose a port from 1024–65535.")
    os.umask(0o077)
    path=data_dir()/"memory.sqlite"
    with connect(path):pass
    token=secrets.token_urlsafe(32)
    server=ThreadingHTTPServer(("127.0.0.1",port),make_handler(path,token,port))
    print(f"Mockingjay: http://127.0.0.1:{port}/ (local only; do not expose to a network).",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:print("\nMockingjay stopped.")
    finally:server.server_close()
