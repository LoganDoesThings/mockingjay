import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mockingjay as m

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=m.connect(Path(self.tmp.name)/"test.sqlite")
        self.record={"title":"Study of pendulums","text":"Physics experiment on pendulum oscillation.","source_id":"test-source","source":"synthetic fixture","category":"education","attribution":"fixture"}
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def test_candidates_and_approval(self):
        self.assertEqual(m.add_record(self.db,self.record),1)
        self.assertEqual(m.search(self.db,"physics"),[])
        self.assertEqual(len(m.search(self.db,"physics",candidates=True)),1)
        self.assertEqual(m.add_record(self.db,self.record),0)
        self.assertEqual(m.approve_source(self.db,"test-source"),1)
        self.assertEqual(m.search(self.db,"physics")[0]["source_id"],"test-source")
    def test_forget(self):
        m.add_record(self.db,self.record,True)
        self.assertEqual(m.remove_source(self.db,"test-source"),1)
        self.assertEqual(m.search(self.db,"pendulums",candidates=True),[])
    def test_chunks(self):
        s="some words "*400
        chunks=list(m.chunks(s))
        self.assertGreater(len(chunks),1)
        self.assertTrue(all(len(c)<=1500 for c in chunks))
    def test_local_only_reviewed_and_sources(self):
        m.add_record(self.db,self.record,True)
        m.add_record(self.db,{"title":"Physics secret","text":"PRIVATE CANDIDATE","source_id":"unreviewed"})
        calls=[]
        def transport(url,data):
            calls.append((url,data))
            return {"message":{"content":"Test answer"}}
        with patch.dict(os.environ,{"MOCKINGJAY_LOCAL_URL":"http://127.0.0.1:11434"}):
            answer,refs=m.local_answer(self.db,"physics",transport=transport)
        self.assertEqual(answer,"Test answer");self.assertEqual(len(refs),1)
        self.assertNotIn("PRIVATE CANDIDATE",str(calls))
        self.assertIn("pendulum",str(calls))
        self.assertEqual(calls[0][0],"http://127.0.0.1:11434/api/chat")
    def test_low_memory_configuration(self):
        calls=[]
        def transport(url,data):
            calls.append(data)
            return {"message":{"content":"OK"}}
        with patch.dict(os.environ,{"MOCKINGJAY_NUM_CTX":"4096","MOCKINGJAY_NUM_PREDICT":"512"}):
            m.local_answer(self.db,"short question",transport=transport)
        self.assertEqual(calls[0]["options"]["num_ctx"],4096)
        self.assertEqual(calls[0]["options"]["num_predict"],512)
        with patch.dict(os.environ,{"MOCKINGJAY_NUM_CTX":"not-a-number"}):
            with self.assertRaises(ValueError): m.local_answer(self.db,"test",transport=transport)
    def test_small_context_limits_evidence_and_history(self):
        for i in range(4):
            m.add_record(self.db,{"title":"Long physics record "+str(i),"text":"physics experiment "*75,"source_id":"long-"+str(i)},True)
        calls=[]
        def transport(url,data):
            calls.append(data)
            return {"message":{"content":"OK"}}
        history=[{"role":"user","content":"earlier "*225} for _ in range(6)]
        with patch.dict(os.environ,{"MOCKINGJAY_NUM_CTX":"2048","MOCKINGJAY_NUM_PREDICT":"512"}):
            _,refs=m.local_answer(self.db,"physics",history,transport)
        self.assertLess(len(refs),4)
        self.assertEqual(calls[0]["messages"][-1]["content"],"physics")
        for r in refs:
            self.assertIn(r["id"],calls[0]["messages"][1]["content"])
        self.assertLess(len(calls[0]["messages"]),9)
    def test_local_remote_refused(self):
        with patch.dict(os.environ,{"MOCKINGJAY_LOCAL_URL":"http://example.com"}):
            with self.assertRaises(ValueError): m.local_url()
    def test_cloud_confirm_and_isolation(self):
        calls=[]
        m.add_record(self.db,self.record,True)
        def transport(url,data,headers):
            calls.append((url,data,headers))
            return {"choices":[{"message":{"content":"ok"}}]}
        with patch.dict(os.environ,{"MOCKINGJAY_CLOUD_URL":"https://example.invalid/v1/chat/completions","MOCKINGJAY_CLOUD_MODEL":"example","MOCKINGJAY_CLOUD_KEY":"fake"}):
            with self.assertRaises(ValueError): m.cloud_answer("public question",transport=transport)
            self.assertEqual(calls,[])
            self.assertEqual(m.cloud_answer("public question",confirmed=True,transport=transport),"ok")
        self.assertNotIn("pendulum",str(calls))
        self.assertIn("public question",str(calls))
    def test_query_literal_and_permissions(self):
        m.add_record(self.db,self.record,True)
        self.assertEqual(len(m.search(self.db, 'physics" OR (*')) ,1)
        self.assertEqual((Path(self.tmp.name)/"test.sqlite").stat().st_mode & 0o777,0o600)

if __name__=="__main__":unittest.main()
