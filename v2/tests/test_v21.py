import os
import sys
import sqlite3
import tempfile
import unittest
import json
import threading
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mockingjay as m
import semantic
import archive_ingest as ingest
import webapp
import research

class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=m.connect(Path(self.tmp.name)/"memory.sqlite")
        m.add_record(self.db,{"title":"Pendulum","text":"A swinging physics experiment","source_id":"a"},True)
        m.add_record(self.db,{"title":"Private candidate","text":"NEVER INDEX THIS","source_id":"b"})
        self.calls=[]
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def transport(self,url,data):
        self.calls.append((url,data))
        return {"embeddings":[[0.9,0.1] for _ in data["input"]]}
    def test_index_only_reviewed_and_semantic(self):
        self.assertEqual(semantic.index(self.db,transport=self.transport),1)
        self.assertNotIn("NEVER INDEX",str(self.calls))
        self.assertEqual(semantic.index(self.db,transport=self.transport),0)
        self.assertEqual(semantic.retrieve(self.db,"oscillation",transport=self.transport)[0]["source_id"],"a")
        with patch.dict(os.environ,{"MOCKINGJAY_SEMANTIC":"1"}):
            self.assertEqual(semantic.hybrid(self.db,"oscillation",transport=self.transport)[0]["source_id"],"a")
        self.assertEqual(m.remove_source(self.db,"a"),1)
        self.assertEqual(self.db.execute("select count(*) from memory_vector").fetchone()[0],0)
    def test_vector_rejects_invalid(self):
        for v in ([float("nan")],[0],["bad"],[True]):
            with self.assertRaises(RuntimeError):semantic.vector(v)
    def test_candidate_scope(self):
        self.assertEqual(m.search(self.db,"private",candidates=True,candidate_only=True)[0]["source_id"],"b")
        self.assertEqual(m.search(self.db,"pendulum",candidates=True,candidate_only=True),[])

class ArchiveTests(unittest.TestCase):
    def test_source_scope_and_aggregation(self):
        c=sqlite3.connect(":memory:");c.row_factory=sqlite3.Row
        c.execute("""CREATE TABLE events(id integer,platform,account,event_type,year,month,content,direction,counterparty,source_record,source_file,display_time,title,attribution)""")
        c.executemany("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",[
          (1,"Snapchat","first","Chat record","2022","2022-09","own message","Sent","friend","1","file","2022-09-01","Chat","owner"),
          (2,"Snapchat","first","Chat record","2022","2022-09","other person's message","Received","friend","2","file","2022-09-01","Chat","other"),
          (3,"Snapchat","second","Chat record","2022","2022-09","different account","Sent","friend","3","file","2022-09-02","Chat","owner")])
        self.assertEqual(ingest.signature(c),"lifetime")
        summary=list(ingest.aggregate(c,"lifetime","test.sqlite"))
        self.assertEqual(len(summary),2);self.assertNotIn("own message",str(summary))
        own=list(ingest.outgoing(c,"lifetime","test.sqlite","Snapchat","first","friend",20,0))
        self.assertEqual(len(own),1);self.assertEqual(own[0]["text"],"own message")
        self.assertFalse(own[0]["reviewed"])
        with self.assertRaises(ValueError):list(ingest.outgoing(c,"lifetime","x","Gmail","first",None,1,0))
        c.close()

class ResearchTests(unittest.TestCase):
    def test_search_confirmation_and_url_filter(self):
        with patch.dict(os.environ,{"MOCKINGJAY_SEARCH_URL":"http://127.0.0.1:8080"}):
            calls=[]
            def transport(url,query):
                calls.append((url,query))
                return {"results":[{"title":"Public page","url":"https://example.com","content":"snippet"},{"title":"bad","url":"javascript:alert(1)"}]}
            with self.assertRaises(ValueError):research.web_search("public query",transport=transport)
            self.assertEqual(calls,[])
            self.assertEqual(len(research.web_search("public query",True,transport)),1)
            self.assertEqual(calls,[("http://127.0.0.1:8080/search","public query")])
    def test_remote_search_endpoint_refused(self):
        with patch.dict(os.environ,{"MOCKINGJAY_SEARCH_URL":"http://example.org"}):
            with self.assertRaises(ValueError):research.endpoint()

class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"memory.sqlite"
        with m.connect(self.path) as db:m.add_record(db,{"title":"Test note","text":"A private physics memory","source_id":"x"})
        self.calls=[]
        def local(db,prompt,history):self.calls.append(("local",prompt,history));return ("mock reply",m.search(db,prompt))
        def cloud(prompt,confirmed):self.calls.append(("cloud",prompt,confirmed));return "mock cloud"
        self.server=ThreadingHTTPServer(("127.0.0.1",0),webapp.BaseHTTPRequestHandler);self.port=self.server.server_port
        self.server.RequestHandlerClass=webapp.make_handler(self.path,"secret",self.port,local,cloud)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.port}"
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def post(self,path,payload=None,token="secret",origin=None,host=None):
        headers={"Content-Type":"application/json","X-Mockingjay-Token":token}
        if origin:headers["Origin"]=origin
        if host:headers["Host"]=host
        req=urllib.request.Request(self.base+"/api/"+path,data=json.dumps(payload or {}).encode(),headers=headers)
        with urllib.request.urlopen(req,timeout=3) as r:return json.load(r)
    def test_host_origin_and_csrf(self):
        for opts in ({"token":"bad"},{"origin":"https://evil.invalid"},{"host":"evil.invalid"}):
            with self.assertRaises(urllib.error.HTTPError) as cm:self.post("status",**opts)
            self.assertEqual(cm.exception.code,403)
        with urllib.request.urlopen(self.base+"/") as r:
            html=r.read().decode()
            self.assertIn('content="secret"',html);self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertIn("frame-ancestors 'none'",r.headers["Content-Security-Policy"])
    def test_browser_routes_and_query_strings(self):
        for path in ("/","/?refresh=1","/index.html","/index.html?home=1"):
            with urllib.request.urlopen(self.base+path) as response:
                self.assertEqual(response.status,200)
                self.assertIn(b'content="secret"',response.read())
        with urllib.request.urlopen(self.base+"/app.js?v=1") as response:
            self.assertEqual(response.status,200)
        with urllib.request.urlopen(self.base+"/favicon.ico") as response:
            self.assertEqual(response.status,204)
        for path in ("/unknown","/memory.sqlite","/api/status","/../webapp.py"):
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(self.base+path)
            self.assertEqual(cm.exception.code,404)
    def test_tailnet_owner_only(self):
        host="mockingjay.example-tail.ts.net"
        login="example-owner@example.invalid"
        self.server.RequestHandlerClass=webapp.make_handler(self.path,"secret",self.port,tailnet=(host,login))
        allowed={"Host":host,"X-Forwarded-Host":host,"X-Forwarded-Proto":"https","Tailscale-User-Login":login}
        def request(headers,post=False):
            req=urllib.request.Request(self.base+("/api/status" if post else "/"),data=b"{}" if post else None,headers=headers)
            with urllib.request.urlopen(req,timeout=3) as r:return r.read()
        self.assertIn(b'content="secret"',request(allowed))
        post_headers=dict(allowed,**{"Origin":"https://"+host,"Content-Type":"application/json","X-Mockingjay-Token":"secret"})
        self.assertEqual(json.loads(request(post_headers,True))["sources"],1)
        denied=[dict(allowed,**{"Tailscale-User-Login":"other@example.invalid"}),
                {k:v for k,v in allowed.items() if k!="Tailscale-User-Login"},
                dict(allowed,**{"X-Forwarded-Proto":"http"}),
                dict(allowed,**{"Host":"evil.invalid"}),
                dict(allowed,**{"Host":f"127.0.0.1:{self.port}","X-Forwarded-Host":f"127.0.0.1:{self.port}"})]
        for headers in denied:
            with self.assertRaises(urllib.error.HTTPError) as cm:request(headers)
            self.assertEqual(cm.exception.code,403)
        with patch.dict(os.environ,{"MOCKINGJAY_TAILSCALE_DEBUG":"1"}), patch("builtins.print") as diagnostic:
            with self.assertRaises(urllib.error.HTTPError):
                request(dict(allowed,**{"Tailscale-User-Login":"other@example.invalid"}))
            diagnostic.assert_called_once_with("Mockingjay access check: Tailscale login does not match configured login",flush=True)
        for headers in [dict(post_headers,Origin="https://evil.invalid"),
                        {k:v for k,v in post_headers.items() if k!="Origin"},
                        dict(post_headers,**{"X-Mockingjay-Token":"wrong"})]:
            with self.assertRaises(urllib.error.HTTPError) as cm:request(headers,True)
            self.assertEqual(cm.exception.code,403)
        self.assertEqual(self.post("status")["sources"],1)
    def test_tailnet_configuration(self):
        with patch.dict(os.environ,{"MOCKINGJAY_TAILSCALE_HOST":"","MOCKINGJAY_TAILSCALE_LOGIN":""}):
            self.assertIsNone(webapp.tailnet_settings())
        with patch.dict(os.environ,{"MOCKINGJAY_TAILSCALE_HOST":"mockingjay.example-tail.ts.net.","MOCKINGJAY_TAILSCALE_LOGIN":"owner@example.invalid"}):
            self.assertEqual(webapp.tailnet_settings(),("mockingjay.example-tail.ts.net","owner@example.invalid"))
        for host,login in [("0.0.0.0","owner@example.invalid"),("mockingjay.example-tail.ts.net",""),("https://foo.ts.net","owner@example.invalid")]:
            with patch.dict(os.environ,{"MOCKINGJAY_TAILSCALE_HOST":host,"MOCKINGJAY_TAILSCALE_LOGIN":login}):
                with self.assertRaises(ValueError):webapp.tailnet_settings()
    def test_memory_review_routes(self):
        s=self.post("status");self.assertEqual(s["reviewed"],0)
        self.assertEqual(self.post("sources",{"query":"Test","candidates":True})["rows"][0]["source_id"],"x")
        self.assertEqual(len(self.post("search",{"query":"physics"})["rows"]),0)
        self.assertEqual(len(self.post("source",{"source_id":"x"})["rows"]),1)
        with self.assertRaises(urllib.error.HTTPError):self.post("approve",{"source_id":"x"})
        self.assertEqual(self.post("approve",{"source_id":"x","confirmed":True})["changed"],1)
        self.assertEqual(len(self.post("search",{"query":"physics"})["rows"]),1)
        self.assertEqual(self.post("forget",{"source_id":"x","confirmed":True})["changed"],1)
        self.assertEqual(self.post("status")["sources"],0)
    def test_chat_cloud_isolation(self):
        self.post("approve",{"source_id":"x","confirmed":True})
        d=self.post("chat",{"prompt":"physics","history":[]})
        self.assertEqual(d["mode"],"local");self.assertEqual(len(d["sources"]),1)
        with self.assertRaises(urllib.error.HTTPError):self.post("cloud",{"prompt":"public"})
        d=self.post("cloud",{"prompt":"public","confirmed":True,"history":[{"role":"user","content":"private"}]})
        self.assertEqual(d["mode"],"cloud");self.assertEqual(self.calls[-1],("cloud","public",True))

if __name__=="__main__":unittest.main()
