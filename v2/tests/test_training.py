import json,os,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import training as t
class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(id=f"id-{i}",group=f"group-{i//2}",prompt=f"Prompt {i}",answer=f"Answer {i}",reviewed=True) for i in range(12)]
        self.rows.append(dict(id="candidate",group="private",prompt="PRIVATE DRAFT",answer="unreviewed",reviewed=False))
    def test_split_excludes_candidates_and_holds_out_groups(self):
        train,ev,groups=t.split(self.rows)
        self.assertEqual(len(train)+len(ev),12)
        self.assertTrue(groups)
        self.assertNotIn("PRIVATE DRAFT",str(train+ev))
        self.assertTrue(all("completion" in r and r["completion"][0]["role"]=="assistant" for r in train+ev))
        self.assertEqual((train,ev,groups),t.split(self.rows))
    def test_approval_not_mutating_source(self):
        result=t.review_copy(self.rows,["candidate"])
        self.assertTrue(result[-1]["reviewed"])
        self.assertFalse(self.rows[-1]["reviewed"])
        with self.assertRaises(ValueError):t.review_copy(self.rows,["missing"])
    def test_export_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"dataset";manifest=t.export(self.rows,out)
            self.assertEqual(manifest["excluded_unreviewed"],1)
            self.assertEqual((out/"train.jsonl").stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError):t.export(self.rows,out)
if __name__=="__main__":unittest.main()
