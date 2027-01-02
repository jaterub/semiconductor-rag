"""One question to Claude, through Claude Code and the login of this computer. The project holds no key."""

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

MODEL = "claude-opus-5-6"


def ask(rules, text, schema, model=MODEL, meter=None):
    """Return an answer with the shape of the schema. The meter receives what the call used, also if it failed."""
    claude = shutil.which("claude")
    if not claude:
        raise RuntimeError("Claude Code is not installed")
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "rules.txt").write_text(rules, encoding="utf-8")
        # No tools, no personal settings and no saved session: the model only sees the rules and the text.
        command = [claude, "-p", "--model", model, "--safe-mode", "--tools", "", "--strict-mcp-config",
                   "--no-session-persistence", "--system-prompt-file", "rules.txt",
                   "--output-format", "json", "--json-schema", json.dumps(schema)]
        # Each question sends different passages: storing them in the cache costs more and nobody reads them again.
        env = os.environ | {"DISABLE_PROMPT_CACHING": "1"}
        start = time.monotonic()
        try:
            done = subprocess.run(command, input=text, cwd=folder, capture_output=True, encoding="utf-8",
                                  timeout=180, check=False, env=env)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Claude Code took more than three minutes") from None
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError(done.stderr.strip() or "Claude Code gave no answer") from None
    failed = bool(reply.get("is_error")) or "structured_output" not in reply
    if meter:
        used = reply.get("usage") or {}
        sent = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        meter({"input": sum(used.get(key) or 0 for key in sent), "output": used.get("output_tokens") or 0,
               "cache_read": used.get("cache_read_input_tokens") or 0,
               "cache_write": used.get("cache_creation_input_tokens") or 0,
               "cost": reply.get("total_cost_usd") or 0, "seconds": round(time.monotonic() - start, 1), "failed": failed})
    if failed:
        raise RuntimeError(reply.get("result") or "no valid answer")
    return reply["structured_output"]
