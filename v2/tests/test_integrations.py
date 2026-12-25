import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

import integrations
import mcp_server
import mockingjay
import semantic
import voice


class IntegrationsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"MOCKINGJAY_DATA_DIR": str(self.root),
                                          "MOCKINGJAY_EMBED_MODEL": "test"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.db = mockingjay.connect(self.root/"memory.sqlite")
        self.addCleanup(self.db.close)
        mockingjay.add_record(self.db, {"title":"physics reviewed", "text":"physics approved"}, True)
        mockingjay.add_record(self.db, {"title":"physics candidate", "text":"physics hidden"}, False)
        self.db.commit()

    def test_doctor_reveals_no_paths(self):
        with patch.dict(os.environ, {"MOCKINGJAY_PIPER_MODEL": "/secret/path"}):
            result = integrations.doctor()
        self.assertTrue(all(type(value) is bool for value in result.values()))
        self.assertFalse(result["piper_model"])

    def test_mcp_readonly_and_reviewed(self):
        self.assertEqual(mcp_server.counts(), {"chunks": 2, "reviewed_chunks": 1})
        rows = mcp_server.approved_search("physics")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "physics approved")
        db = mcp_server.read_db()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM memory")
        finally:
            db.close()

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP optional dependency absent")
    def test_mcp_stdio_default_and_optin(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def check(allow):
            args = [str(Path(mockingjay.__file__).resolve()), "mcp-server"]
            if allow:
                args.append("--allow-memory")
            server = StdioServerParameters(command=sys.executable, args=args, env=dict(os.environ))
            async with stdio_client(server) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listing = await session.list_tools()
                    names = {t.name for t in listing.tools}
                    self.assertEqual(names, {"memory_counts", "memory_search"} if allow else {"memory_counts"})
                    results = await session.call_tool("memory_counts", {})
                    self.assertFalse(results.isError)
                    if allow:
                        result = await session.call_tool("memory_search", {"query":"physics"})
                        self.assertFalse(result.isError)
                        data = json.dumps(result.model_dump())
                        self.assertIn("physics approved", data)
                        self.assertNotIn("physics hidden", data)
        asyncio.run(asyncio.wait_for(check(False), 15))
        asyncio.run(asyncio.wait_for(check(True), 15))

    def test_native_scores_and_fallback(self):
        for row in self.db.execute("SELECT id FROM memory"):
            self.db.execute("INSERT INTO memory_vector VALUES(?,?,?,?)",
                            (row[0], "test", 2, struct.pack("<ff", 1, 0)))
        self.db.commit()
        def embedding(*args): return {"embeddings": [[1,0]]}
        with patch.dict(os.environ, {"MOCKINGJAY_VECTOR_BACKEND":"sqlite-vec"}):
            # Exercise native SQL with a stand-in function, then fallback.
            self.db.create_function("vec_version", 0, lambda: "test")
            self.db.create_function("vec_distance_cosine", 2, lambda a,b: 0.0)
            rows=semantic.retrieve(self.db, "physics", transport=embedding)
            self.assertEqual([r["text"] for r in rows], ["physics approved"])
            with patch.object(semantic, "vec_scores", side_effect=ImportError):
                rows=semantic.retrieve(self.db, "physics", transport=embedding)
            self.assertEqual([r["text"] for r in rows], ["physics approved"])

    def test_voice_local_only_and_cleanup(self):
        wav = self.root/"input.wav"
        wav.write_bytes(b"RIFF0000WAVE" + b"0"*40)
        calls = []
        def run(args, timeout, data=None):
            calls.append(args)
            if "-otxt" in args:
                Path(args[-1]+".txt").write_text("local transcript")
            else:
                Path(args[-1]).write_bytes(wav.read_bytes())
        with patch.object(voice, "tool", side_effect=lambda setting, default: default), \
             patch.object(voice, "model", return_value="/local/model"):
            self.assertEqual(voice.transcribe(wav, run), "local transcript")
        self.assertIn("-protocol_whitelist", calls[0])
        self.assertIn("-ng", calls[1])
        self.assertFalse(Path(calls[1][-1]+".txt").exists())

    def test_piper_output_private_and_no_overwrite(self):
        output = self.root/"speech.wav"
        def run(args, timeout, data):
            self.assertEqual(data, b"local words")
            self.assertNotIn("local words", args)
            Path(args[-1]).write_bytes(b"RIFF0000WAVE" + b"0"*40)
        with patch.object(voice, "module_found", return_value=True), \
             patch.object(voice, "model", return_value="/local/model"):
            voice.speak("local words", output, run)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                voice.speak("local words", output, run)

    def test_voice_rejects_bad_input(self):
        bad = self.root/"playlist.m3u"
        bad.write_text("https://example.invalid/audio")
        with self.assertRaises(ValueError):
            voice.transcribe(bad)
        with self.assertRaises(ValueError):
            voice.speak("x"*2001, self.root/"out.wav")


if __name__ == "__main__":
    unittest.main()
