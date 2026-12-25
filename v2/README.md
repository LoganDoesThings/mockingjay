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
- Model: local Ollama REST endpoint, loopback only, configurable context and output with compact defaults (4096/512 tokens).
- Hybrid: explicit one-shot HTTPS OpenAI-compatible completion; never automatically falls back to cloud or includes local memories/history.
- Private data lives outside the repository under `~/.local/share/mockingjay` by default. The directory must be mode 700 and database mode 600. These permissions are not encryption; use encrypted storage and backed-up archives. The CLI is designed for a trusted single-user machine, not a public service.
- Memory context is treated as untrusted text, not instructions. There is no tool execution or autonomous external access in this release.

### Low-VRAM Linux profile

Start on a 4 GiB GPU or older CPU with the default 4096-token context (not all model
weights/runtime buffers necessarily fit on the GPU). Test the smaller Qwen3 model
if offloading is slow. A single model should be loaded at a time on tight VRAM.

```sh
export MOCKINGJAY_MODEL=qwen3:4b-instruct
export MOCKINGJAY_NUM_CTX=4096
export MOCKINGJAY_NUM_PREDICT=512
python3 mockingjay.py serve
# in another terminal, during or after a response:
ollama ps
nvidia-smi
```

Use `ollama pull qwen3:1.7b` and `export MOCKINGJAY_MODEL=qwen3:1.7b` if
necessary; restart Mockingjay after changing its environment. The smaller model is a
fallback for basic chat, not a like-for-like reasoning replacement. The program
reduces retrieved records and recent history to an approximate input budget;
the actual tokenizer and VRAM allocation vary. Check model placement and response
speed before increasing context or enabling embeddings. No GPU driver changes
are required just to attempt the test.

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

### Import the consolidated memory ZIP directly from mounted Google Drive

If Google Drive is already mounted on your Linux computer (GNOME Files, rclone
mount, or another trusted filesystem), pass the exact full path to the ZIP:

```sh
python3 mockingjay.py import-pack "/path/to/mounted/Drive/Mockingjay_Personal_Memory_Pack.zip"
# Optionally preview the small profile without a database write:
python3 mockingjay.py import-pack "/path/to/mounted/Drive/Mockingjay_Personal_Memory_Pack.zip" --preview-core
```

No manual downloading or unzipping, OAuth tokens, extra Drive API credentials, or
new dependencies are necessary. The mount handles its own authenticated read.
The importer reads a bounded ZIP in memory and validates the three expected JSONL
members, source IDs, size limits and optional `--sha256` checksum before opening
the database. It never extracts files or automatically approves memory. Re-import
of an identical pack does not duplicate chunks; updated source contents are not
automatically treated as replacements. Approve individually in the Memory
library; the raw ZIP stays in Drive. Only use the mounted private copy you
trust. Never put the private Drive path, archive, or credentials into Git.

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

## 2.1 — Local dashboard, archive ingestion and semantic retrieval

Run the browser interface on the same Linux machine:
```sh
python3 mockingjay.py serve
```
Open http://127.0.0.1:8765/ in your browser. It includes local chat, explicit one-shot cloud chat, searchable source catalog, full chunk inspection, memory approval/deletion, owner-confirmed notes, category counts and system configuration. The UI is bound to loopback only. Optional authenticated private Tailscale Serve is supported as described below; do not use public tunnels, Funnel, direct network binds or router port forwarding. No chat transcripts are persisted by the dashboard; conversation history is held in the current page and cleared on reload or New conversation. It is not a substitute for OS access controls or disk encryption.

### Phone access via private Tailscale Serve (optional)

Install Tailscale on the Linux host and the phone, connect both to the same tailnet,
and enable HTTPS certificates in your tailnet if needed. This is NOT Tailscale
Funnel. Update this branch before running the following. The HTTP backend remains
bound to 127.0.0.1. Only the listed Tailscale login can access the proxied UI.
The host trusts local processes and Tailscale Serve's identity headers; do not
expose port 8765 or restart the backend on a network interface.

```sh
# Check existing Serve/Funnel mappings before adding one.
tailscale serve status
tailscale funnel status
# Set the exact device hostname (no https:// or port).
export MOCKINGJAY_TAILSCALE_HOST="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
# Replace the example with your phone's actual Tailscale account login.
export MOCKINGJAY_TAILSCALE_LOGIN="owner@example.invalid"
# From the v2 directory:
python3 mockingjay.py serve
```

In a second Linux terminal, if HTTPS port 443 is not already serving something
else and no public Funnel mapping is active:

```sh
sudo tailscale serve --bg --https=443 http://127.0.0.1:8765
tailscale serve status
```

Open the printed HTTPS URL in your phone browser while Tailscale is connected.
An exact allowed login and Serve-provided HTTPS/host identity headers are required
for every remote request. Requests through Funnel, other logins, wrong domains,
or a missing identity are refused. A direct loopback browser still works.
The identity is user-specific, not device-specific; any allowed device signed
in as that login and permitted by the tailnet access rules can connect. Use
tailnet policy to narrow access further. Certificate issuance can disclose the
device's DNS name in public certificate transparency logs; the application itself
is private. Don't configure this on a shared/untrusted Linux login.

To stop only the HTTPS port 443 Serve mapping:

```sh
sudo tailscale serve --https=443 off
```

Stop Mockingjay with Ctrl+C if running in the terminal. The proxy may persist across
restarts with --bg, but the assistant requires its process and Ollama to be running.
Test from your actual phone; mock integration tests cover the header checks, not a
live tailnet. See https://tailscale.com/docs/features/tailscale-serve for current setup.

### Personal archives (offline, opt-in)
The new adapter accepts read-only SQLite files in the lifetime archive schema and the current Snapchat catalog schema. Its default output is **account-separated, year/month grouped record counts**, never raw chat, email or account security content.
```sh
python3 archive_ingest.py /path/to/Lifetime_Master.sqlite /private/lifetime_timeline.jsonl
python3 archive_ingest.py /path/to/LoganDoesThings_Snapchat.sqlite /private/current_snapchat_timeline.jsonl
python3 mockingjay.py import-jsonl /private/lifetime_timeline.jsonl
python3 mockingjay.py import-jsonl /private/current_snapchat_timeline.jsonl
```
Source records remain unapproved. Use the Memory library to inspect and approve them. Export counts are not claims about someone's entire life, actual game hours or other people's intentions.

If you deliberately want to retrieve **your own outgoing message text**, scope an export to the actual platform and exact account value in the original database. Example with synthetic names:
```sh
python3 archive_ingest.py /path/to/Lifetime_Master.sqlite /private/own_outgoing.jsonl \
  --outgoing --platform Discord --account EXAMPLE_ACCOUNT --contact 'EXAMPLE_CONTACT' --limit 1000
python3 mockingjay.py import-jsonl /private/own_outgoing.jsonl
```
Use the exact exported conversation label, or omit --contact to cover the selected account. --after allows pagination by source database row ID; read the last source ID/row locator in the output to resume. The limit is at most 50,000 per export. The current Snapchat adapter accepts outgoing TEXT rows only. Earlier Snapchat chat records may contain non-text references. The importer preserves attribution and source record references but cannot verify authorship beyond the export labels. No automatic inclusion of other participants' messages. Keep both originals and outputs private; don't train directly on raw personal conversations or credentials. Review and minimize content before approving. Existing output files are never overwritten.

### Semantic memory (optional, local)
```sh
ollama pull embeddinggemma:300m
python3 mockingjay.py embed-index --limit 500
export MOCKINGJAY_SEMANTIC=1
python3 mockingjay.py serve
```
The index generates embeddings only for reviewed chunks. Repeat the command to add new reviewed records (optionally use --category). Query-time retrieval combines SQLite keyword ranking and local cosine similarity. If the local embedding service is unavailable, it uses keyword retrieval rather than automatically sending data anywhere. Embeddings are private derived data, and deleting a source removes its vector rows. This first index uses a bounded brute-force search (20,000 vectors per embedding model); switch to a dedicated local vector engine for substantially larger collections. Model tags and performance may vary; only enable after testing the selected model locally.

### Explicit web research (optional)
Run a locally configured SearXNG service per https://docs.searxng.org/ and enable JSON output in its settings. Set:
```sh
export MOCKINGJAY_SEARCH_URL=http://127.0.0.1:8080
python3 mockingjay.py research "a public research topic"
# Or restart the dashboard and choose Web research.
```
The query must be confirmed; only the typed query is passed to SearXNG, which can forward it to upstream search engines. No memories or conversation excerpts are attached. This release returns search snippets and links, not full page ingestion or validated answers. Treat all results as untrusted. There is no autonomous browsing, code execution, shell access or action-taking.

The tests now cover the local HTTP API, cross-origin/host/token protections, archive scope, semantic index isolation/removal and explicit cloud/search paths using mock services. No live Ollama model or live SearXNG service is required for automated tests. Actual inference and browser rendering should be smoke-tested on the deployment machine.

### Personalization training preparation
The separate training utility creates a **reviewed, supervised prompt/completion dataset** without reading the memory database or exporting raw conversations. It accepts a private JSONL candidate file containing `id`, `group`, `prompt`, `answer`, and `reviewed` (boolean). Use it to shape tone, safe decisions, support for your goals, and honest reasoning. Keep factual personal memories in RAG, where they can be corrected or removed.

```sh
python3 training.py inspect /private/style_candidates.jsonl --show
# Approve only IDs whose contents you have read and endorse.
python3 training.py approve /private/style_candidates.jsonl /private/style_reviewed.jsonl --ids example-01 example-02
# After reviewing examples across at least five separate topic groups:
python3 training.py export /private/style_reviewed.jsonl /private/assistant_dataset
```
Only reviewed examples enter train/eval JSONL. The deterministic topic-group split prevents the same group from appearing on both sides, and duplicate prompt/answer pairs are removed. This is dataset preparation, not fine-tuning: use a much larger, diverse, carefully reviewed dataset and a separate real-world evaluation suite, then compare against the untouched base model before adopting an adapter. QLoRA with Hugging Face PEFT is a potential next step once GPU compatibility and available VRAM are verified. Never upload private datasets or adapters to public repositories. No training dependencies are included in the foundation.

## Optional integration layer

Mockingjay is the orchestrator, not a replacement for every underlying engine.
Install optional tools individually after the baseline is stable. All features
continue to work without these optional dependencies. Run:

```sh
python3 mockingjay.py doctor
```

This checks installed commands, packages and configuration flags only. It
does not contact services, download models, reveal paths/keys, or benchmark
hardware. Ollama already uses llama.cpp in its usual local GGUF runner; no
second model server is required. Keep one large GPU workload active at a time.

### Local speech (terminal first)

- [whisper.cpp](https://github.com/ggml-org/whisper.cpp): build for your CPU,
  using official instructions; on older AVX-only CPUs do not use AVX2 builds.
  Start with a small English model (tiny.en or base.en) and CPU inference.
- FFmpeg: use your distribution's trusted package. Whisper handles up to the
  first 60 seconds of WAV, Ogg, WebM, M4A/MP4 or MP3 input (8 MiB maximum).
- [Piper](https://github.com/OHF-Voice/piper1-gpl): use a separate Python
  environment, Piper 1.9+ (<2), and a locally downloaded licensed voice
  (.onnx and its matching .onnx.json). The new module name is piper_tts.
  Check that ONNX Runtime supports your machine. No voice model is bundled.

```sh
python3 -m venv ~/.local/share/mockingjay-tools
source ~/.local/share/mockingjay-tools/bin/activate
python -m pip install 'piper-tts>=1.9,<2'
export MOCKINGJAY_WHISPER_BIN=/absolute/path/to/whisper-cli
export MOCKINGJAY_WHISPER_MODEL=/absolute/path/to/ggml-tiny.en.bin
export MOCKINGJAY_PIPER_MODEL=/absolute/path/to/voice.onnx
python mockingjay.py transcribe /private/recording.wav
printf '%s' 'Hello. Mockingjay is online.' | python mockingjay.py speak /private/greeting.wav
```

These commands use temporary local files and bounded subprocesses. Transcripts
are printed, not inserted into memory, and speech output is a new private WAV.
No shell or cloud audio endpoint is used. Audio capture, streaming, wake words
and speech playback in the Tailscale dashboard are not enabled in this release.
Actual inference requires installed local executables/models and a device test.

### MCP tool bridge (optional)

The [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) v1
connects local clients over stdio. In the optional tools environment:

```sh
python -m pip install 'mcp>=1,<2'
python mockingjay.py mcp-server
```

Configure a trusted local MCP client to launch the absolute tools-venv Python
path with args [absolute path to mockingjay.py, "mcp-server"]. The default
tool only gives aggregate memory counts. Adding "--allow-memory" deliberately
enables a read-only search over **reviewed** chunks (maximum five).
Use this only with a local client you trust: a client or its remote model may
transmit tool results. There's no network listener, access to candidate
memories, write tool, browser endpoint or shell-execution tool. It does not
make Mockingjay an MCP client yet.

### Native vector search (optional)

```sh
python -m pip install sqlite-vec
export MOCKINGJAY_SEMANTIC=1
export MOCKINGJAY_VECTOR_BACKEND=sqlite-vec
# After installing/testing the embedding model and reviewing sources:
python mockingjay.py embed-index --limit 100
python mockingjay.py chat
```

[sqlite-vec](https://alexgarcia.xyz/sqlite-vec/python.html) performs direct
cosine scoring over existing embedding BLOBs. This first integration is a
bounded exact scan, not an ANN index. No database migration is required;
if extension loading or scoring fails, the Python cosine implementation
remains available. To return to keyword-only search, unset
MOCKINGJAY_SEMANTIC. Only install trusted extension packages.

### Coding and future training

[Aider](https://aider.chat/docs/llms/ollama.html) is an optional companion
for interactive source edits in a separate, code-only Git working copy.
Install it using its official instructions, then use the local Ollama model
with explicit review of every proposed edit:

```sh
export OLLAMA_API_BASE=http://127.0.0.1:11434
# In a trusted code-only Git repository (never your personal archive directory):
aider --model ollama_chat/qwen3:4b-instruct --no-auto-commits --no-dirty-commits --no-analytics --no-auto-lint --no-auto-test
```

Check Aider's provider, weak/editor model, config, telemetry and network
settings before starting a session. Never include private archives, .env
files, databases or keys in the working copy; a coding tool can read files
and propose changes. This is an external terminal workflow, not an
autonomous coding tool in the web app. Review diffs, run tests deliberately
and commit only after review. A 4B model may struggle with larger edits.

[Hugging Face PEFT](https://huggingface.co/docs/peft/) is reserved for later
training of reviewed style examples. The existing dataset preparation tool
is usable now. With 4 GiB VRAM and an older GPU, prioritize RAG and don't
install a full training stack until compatibility and remote/private
training options have been evaluated. Private archives remain outside Git.
