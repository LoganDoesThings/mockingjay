import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mockingjay as m
import memory_pack as p

class MemoryPackTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.path=self.root/"pack.zip"
    def tearDown(self):self.tmp.cleanup()
    def make(self,duplicate=False,invalid=False,extra=None):
        with zipfile.ZipFile(self.path,"w",zipfile.ZIP_DEFLATED) as z:
            for i,name in enumerate(p.FILES):
                row={"title":"Synthetic fixture","text":"Memory example\u2028Line separator","source_id":str(0 if duplicate else i),
                     "source":"test","category":"fixture","date":"","attribution":"test","reviewed":True}
                value="invalid JSON" if invalid and i==2 else json.dumps(row,ensure_ascii=False)
                z.writestr(p.PACK_ROOT+"/"+name,value+"\n")
            if extra:z.writestr(extra,"bad")
    def test_validation_import_idempotent(self):
        self.make()
        sha=hashlib.sha256(self.path.read_bytes()).hexdigest()
        records,digest=p.load_pack(self.path,sha)
        self.assertEqual(digest,sha)
        with m.connect(self.root/"db.sqlite") as db:
            self.assertEqual(p.import_pack(db,records,m.add_record),(3,3))
            self.assertEqual(p.import_pack(db,records,m.add_record),(3,0))
            self.assertEqual(db.execute("SELECT sum(reviewed) FROM memory").fetchone()[0],0)
            m.approve_source(db,"0")
            self.assertEqual(p.import_pack(db,records,m.add_record),(3,0))
            self.assertEqual(db.execute("SELECT sum(reviewed) FROM memory").fetchone()[0],1)
    def test_checksum_and_invalid_records(self):
        self.make()
        with self.assertRaises(ValueError):p.load_pack(self.path,"0"*64)
        self.make(invalid=True)
        with self.assertRaises(ValueError):p.load_pack(self.path)
        self.make(duplicate=True)
        with self.assertRaises(ValueError):p.load_pack(self.path)
    def test_paths_and_size(self):
        self.make(extra="../private.db")
        with self.assertRaises(ValueError):p.load_pack(self.path)
        self.path.write_bytes(b"x"*(p.MAX_ZIP+1))
        with self.assertRaises(ValueError):p.load_pack(self.path)
    def test_preview_no_database_write(self):
        from unittest.mock import patch
        self.make()
        dbdir=self.root/"must-not-exist"
        with patch.dict("os.environ",{"MOCKINGJAY_DATA_DIR":str(dbdir)}),patch("builtins.print"):
            self.assertEqual(m.main(["import-pack",str(self.path),"--preview-core"]),0)
        self.assertFalse(dbdir.exists())

if __name__=="__main__":unittest.main()
