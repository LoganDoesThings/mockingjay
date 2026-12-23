# Mockingjay 2.0 — Foundation

A local-first personal assistant, designed for a Linux computer with 16 GB RAM and unknown GPU. The original project's files remain intact. This is an initial CLI, not a trained model.

## Quick start (Linux)

Install Ollama using its official instructions: https://ollama.com/download/linux
Ensure its service is running and accessible only on loopback.

```sh
ollama pull qwen3:4b-instruct
cd v2
python3 mockingjay.py init
python3 mockingjay.py remember "Preferred style" "Be friendly, precise, and candid."
python3 mockingjay.py chat
```

Python 3.10+ with SQLite FTS5 is required; no Python packages or model framework are required. If Ollama is not running already, run `ollama serve` in another terminal. Type /exit to leave. Qwen3 4B is the conservative baseline; `ollama pull qwen3:8b` and `export MOCKINGJAY_MODEL=qwen3:8b` are optional after testing memory and speed. Use `ollama ps`, `free -h`, `lspci | grep -Ei 'vga|3d|display'` (and `nvidia-smi` if available) to inspect hardware. Downloads are about 2.5 GB and 5.2 GB respectively; runtime RAM depends on context, OS and accelerator.

## Architecture
- Personal memory: SQLite with FTS5 full-text retrieval, provenance, historical date, attribution, category and review state.
- Model: local Ollama REST endpoint, loopback only, 8192-token context, short output.
- Hybrid: explicit one-shot HTTPS OpenAI-compatible completion; never automatically falls back to cloud or includes local memories/history.
- Private data lives outside the repository under `~/.local/share/mockingjay` by default. The directory must be mode 700 and database mode 600. These permissions are not encryption; use encrypted storage and backed-up archives. The CLI is designed for a trusted single-user machine, not a public service.
- Memory context is treated as untrusted text, not instructions. There is no tool execution or autonomous external access in this release.

## Import private memories
A JSONL file has one object per line:
```json
{"title":"Example learning record","text":"A short source extract.","source_id":"example-1","source":"local document","category":"education","date":"2020-01-01","attribution":"mixed_or_unverified"}
```
Keep this file outside the repo, e.g. in a private directory. The importer chunks long text and deduplicates identical source chunks. It does not infer authorship. Candidate documents are excluded from model retrieval until approved.

```sh
python3 mockingjay.py import-jsonl /absolute/path/to/private_records.jsonl
python3 mockingjay.py stats
python3 mockingjay.py search "physics" --candidates --limit 10
python3 mockingjay.py approve 'example-1'
python3 mockingjay.py search "physics"
python3 mockingjay.py chat "What did I study in physics?"
python3 mockingjay.py forget 'example-1' --yes
```

Use `--approve` on import only for files you have actually reviewed. Re-importing an updated document does not automatically remove older chunks: forget its source ID first when replacing a source. Forget removes searchable rows; neither SQLite deletion nor this command guarantees forensic erasure, and external backups remain. Do not import passwords, tokens, private images, raw payment data or conversations without appropriate minimization and review.

## Hybrid mode (optional)
Set the trusted provider URL, model and key through shell environment variables. See .env.example. A separate command requires consent before making a cloud request:
```sh
python3 mockingjay.py cloud
```
Cloud mode only sends the one prompt typed into it. It never connects to the memory database, sends local history, or picks up personal excerpts. The provider still sees the typed prompt, so don't include secrets. Use a provider and terms you have reviewed.

## Tests
```sh
python3 -m unittest discover -s tests -v
```
Tests use temporary databases and mock HTTP; they do not download model weights or call a cloud provider. Run a live smoke test after installing Ollama.

## Next
Semantic retrieval/embeddings, dated account-aware import adapters, structured memory review, measured fine-tuning (LoRA), read-only web research, repository sandbox, then voice/desktop UI. Keep future tools permission-scoped, treat web data as untrusted, and evaluate grounding and privacy before deploying. Do not publicly commit private documents, model adapters trained on private records, or secrets.
