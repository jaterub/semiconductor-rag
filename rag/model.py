"""One question to Claude, through Claude Code and the login of this computer. The project holds no key."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

MODEL = "claude-opus-5-6"


def ask(rules, text, schema):
    """Send the rules and the text, and return an answer with the shape of the schema."""
    claude = shutil.which("claude")
    if not claude:
        raise RuntimeError("Claude Code is not installed")
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "rules.txt").write_text(rules, encoding="utf-8")
        # No tools, no personal settings and no saved session: the model only sees the rules and the text.
        command = [claude, "-p", "--model", MODEL, "--safe-mode", "--tools", "", "--strict-mcp-config",
                   "--no-session-persistence", "--system-prompt-file", "rules.txt",
                   "--output-format", "json", "--json-schema", json.dumps(schema)]
        try:
            done = subprocess.run(command, input=text, cwd=folder, capture_output=True, encoding="utf-8",
                                  timeout=180, check=False)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Claude Code took more than three minutes") from None
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError(done.stderr.strip() or "Claude Code gave no answer") from None
    if reply.get("is_error") or "structured_output" not in reply:
        raise RuntimeError(reply.get("result") or "no valid answer")
    return reply["structured_output"]
