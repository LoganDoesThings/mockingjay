"""Read an owner-selected memory ZIP directly from a local or mounted filesystem.

No network/API credentials, extraction, model calls, or automatic approval.
The mounted filesystem handles its own authentication.
"""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

PACK_ROOT="Mockingjay_Personal_Memory_Pack"
FILES=("01_core_profile.jsonl","02_archive_memories.jsonl","03_school_memories.jsonl")
OPTIONAL={"01_profile_review.md","README.md","manifest.json","quarantined_sources.jsonl"}
MAX_ZIP=8*1024*1024
MAX_ITEM=8*1024*1024
MAX_TOTAL=24*1024*1024
MAX_ROWS=10000
FIELDS={"title":400,"text":2_000_000,"source_id":2000,"source":2000,
        "category":80,"date":60,"attribution":120}

def load_pack(path,expected_sha256=None):
    """Validate all three JSONL members before returning records; never extract."""
    path=Path(path).expanduser()
    if not path.is_file():raise ValueError("Provide the exact memory ZIP file on the mounted drive.")
    if expected_sha256 and not re.fullmatch(r"[a-fA-F0-9]{64}",expected_sha256):
        raise ValueError("Expected SHA-256 must contain 64 hexadecimal characters.")
    with path.open("rb") as src:raw=src.read(MAX_ZIP+1)
    if len(raw)>MAX_ZIP:raise ValueError("Memory ZIP exceeds the 8 MiB import limit.")
    digest=hashlib.sha256(raw).hexdigest()
    if expected_sha256 and digest!=expected_sha256.lower():
        raise ValueError("Memory ZIP SHA-256 does not match; no memories imported.")
    result={};seen=set(); members={}; total=0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist())>16:raise ValueError("Unexpected number of ZIP members.")
            for info in z.infolist():
                p=PurePosixPath(info.filename)
                if p.is_absolute() or "\\" in info.filename or ".." in p.parts:
                    raise ValueError("Unsafe ZIP member name.")
                if info.is_dir():
                    if p.parts!=(PACK_ROOT,):raise ValueError("Unexpected directory in memory ZIP.")
                    continue
                if len(p.parts) not in (1,2) or (len(p.parts)==2 and p.parts[0]!=PACK_ROOT):
                    raise ValueError("Unexpected ZIP member path.")
                name=p.name
                if name not in set(FILES)|OPTIONAL or name in members:
                    raise ValueError("Unexpected or duplicate ZIP member.")
                mode=info.external_attr>>16
                if stat.S_ISLNK(mode) or info.flag_bits&1:
                    raise ValueError("Linked or encrypted ZIP members are unsupported.")
                total+=info.file_size
                if info.file_size>MAX_ITEM or total>MAX_TOTAL:
                    raise ValueError("Expanded memory ZIP exceeds safe limits.")
                members[name]=info
            if not set(FILES)<=set(members):raise ValueError("Memory ZIP is missing required JSONL files.")
            for name in FILES:
                rows=[]
                # ZipFile.read verifies CRC; all size budgets validated above.
                text=z.read(members[name]).decode("utf-8-sig")
                for line_no,line in enumerate(text.split("\n"),1):
                    if not line.strip():continue
                    try:
                        row=json.loads(line)
                        if not isinstance(row,dict):raise ValueError
                        selected={}
                        for field,limit in FIELDS.items():
                            value=row.get(field,"" if field=="date" else None)
                            if not isinstance(value,str) or len(value)>limit or (field!="date" and not value.strip()):
                                raise ValueError
                            selected[field]=value
                        source_id=selected["source_id"]
                        if source_id in seen or len(seen)>=MAX_ROWS:raise ValueError
                    except (ValueError,TypeError):
                        raise ValueError(f"Invalid or duplicate memory record in {name} at line {line_no}.") from None
                    seen.add(source_id)
                    selected["reviewed"]=False # a downloaded pack never grants approval
                    rows.append(selected)
                result[name]=rows
    except (zipfile.BadZipFile,UnicodeError,RuntimeError,NotImplementedError,EOFError) as exc:
        raise ValueError("Invalid, corrupted or unsupported memory ZIP; nothing imported.") from None
    if not seen:raise ValueError("Memory ZIP contains no records.")
    return result,digest

def import_pack(db,records,add_record):
    """Insert only candidates. Re-importing exact source chunks is idempotent."""
    docs=inserted=0
    with db:
        for name in FILES:
            for row in records[name]:
                inserted+=add_record(db,row,approve=False)
                docs+=1
    return docs,inserted
