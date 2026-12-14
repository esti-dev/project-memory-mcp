# Project Memory MCP

An MCP server that gives an AI assistant a long-term memory of **project decisions**:
what was decided, why, and what was rejected. Decisions are stored as plain Markdown
files inside the project (`.decisions/`), so they travel with Git and the whole team.

## What it does

| Tool | Purpose |
|---|---|
| `propose_decision` | Create a **draft** of a decision. Nothing is saved yet. |
| `confirm_decision` | Save a draft, only after the user explicitly approved it. |
| `cancel_decision` | Discard a draft. |
| `search_decisions` | Ranked search over saved decisions. |
| `get_decisions_for_file` | Which decisions affect a given file. Call before editing it. |
| `check_conflict` | Find past decisions that a planned change might contradict. |

Key ideas:

- **Approval first.** The model proposes, the human approves, and only then is a decision saved.
- **English storage.** All decisions are stored in English. If you talk to the model in
  another language, it translates the draft and shows you both versions before saving.
- **Evidence, not verdicts.** `check_conflict` returns related decisions (and flags anything
  that was explicitly rejected); the model judges whether there is a real conflict.
- **Safe by design.** No shell access, strict ID formats, size limits on all input and output,
  atomic file writes, and structured errors.

## Install

Requires Python 3.10+.

```bash
git clone <your-repo-url> project-memory-mcp
cd project-memory-mcp
python -m venv .venv
```

Activate the environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- Mac / Linux: `source .venv/bin/activate`

```bash
pip install -e ".[dev]"
pytest
```

## Connect to Claude Desktop

Open the config file (Claude Desktop: **Settings → Developer → Edit Config**) and add
the server. Replace both paths with your own.

**Windows**

```json
{
  "mcpServers": {
    "project-memory": {
      "command": "C:\\path\\to\\project-memory-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "project_memory"],
      "env": {
        "PROJECT_MEMORY_DIR": "C:\\path\\to\\your-project\\.decisions"
      }
    }
  }
}
```

**Mac / Linux**

```json
{
  "mcpServers": {
    "project-memory": {
      "command": "/path/to/project-memory-mcp/.venv/bin/python",
      "args": ["-m", "project_memory"],
      "env": {
        "PROJECT_MEMORY_DIR": "/path/to/your-project/.decisions"
      }
    }
  }
}
```

Then **fully quit and restart** Claude Desktop. The six tools appear under the tools icon.

## Settings

| Environment variable | Meaning | Default |
|---|---|---|
| `PROJECT_MEMORY_DIR` | Folder that holds the decisions | nearest `.decisions` or Git root above the working folder |
| `PROJECT_MEMORY_DRAFT_TTL_HOURS` | Hours a draft waits for approval | `24` |
| `PROJECT_MEMORY_TIMEOUT_SECONDS` | Longest time one tool call may take | `10` |

## Files on disk

```
your-project/
└── .decisions/
    ├── 0001-use-jwt-for-auth.md
    ├── 0002-redis-for-caching.md
    └── .drafts/            # pending drafts (add to .gitignore)
```

Each decision is a Markdown file with a YAML header (id, status, tags, affected files)
followed by Decision / Reason / Rejected alternatives. You can edit them by hand; a damaged
file is skipped and reported instead of breaking the server.

## Test with MCP Inspector

```bash
npx @modelcontextprotocol/inspector@latest python -m project_memory
```

## Errors

Every tool answers with `{"ok": true, "result": "..."}` or
`{"ok": false, "error": {"code": "...", "message": "...", "hint": "..."}}`.
Unexpected failures return `INTERNAL_ERROR`; the details go to the server log on stderr.
A call that takes too long returns TIMEOUT; the work may still finish in the background, so check before retrying.

## Development

```bash
pytest -v
ruff check .
```

Logs are written to stderr only; stdout is reserved for the MCP protocol, so never use `print`.