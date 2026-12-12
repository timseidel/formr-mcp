"""Follow a headless agent live, like a Claude Code session in the terminal.

    python evals/follow.py evals/task-runs/<stamp>/<trial>      # one trial
    python evals/follow.py evals/task-runs/<stamp>/<trial> --full   # tool results untruncated

Prints the agent's messages, tool calls and (shortened) tool results from the trial's
transcript.jsonl as they arrive; ends when the agent's final result is in. Standard library only.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

DIM, BOLD, CYAN, GREEN, RED, YELLOW, RESET = "\033[2m", "\033[1m", "\033[36m", "\033[32m", "\033[31m", "\033[33m", "\033[0m"


def show_input(name: str, inp: dict) -> str:
    if name == "Bash":
        return inp.get("command", "")
    if name in ("Read", "Write", "Edit"):
        extra = ""
        if name == "Write":
            extra = f"  ({len(inp.get('content', ''))} chars)"
        if name == "Edit":
            extra = f"\n{RED}- {inp.get('old_string', '')[:300]}{RESET}\n{GREEN}+ {inp.get('new_string', '')[:300]}{RESET}"
        return inp.get("file_path", "") + extra
    return json.dumps(inp, ensure_ascii=False)[:600]


def show_result(content, limit: int) -> str:
    if isinstance(content, list):
        content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    text = str(content).rstrip()
    lines = text.splitlines()
    if limit and len(lines) > limit:
        text = "\n".join(lines[:limit]) + f"\n… ({len(lines) - limit} more lines)"
    return text


def render(ev: dict, limit: int) -> None:
    kind = ev.get("type")
    if kind == "system" and ev.get("subtype") == "init":
        print(f"{DIM}── session started in {ev.get('cwd')} · model {ev.get('model')} · "
              f"MCP: {[s.get('name') for s in ev.get('mcp_servers', [])]}{RESET}\n")
    elif kind == "assistant":
        for b in ev["message"].get("content", []):
            if b.get("type") == "text" and b["text"].strip():
                print(f"{BOLD}●{RESET} {b['text'].strip()}\n")
            elif b.get("type") == "tool_use":
                name = b["name"].replace("mcp__formr-study__", "formr:")
                print(f"{CYAN}● {name}{RESET} {show_input(b['name'], b.get('input') or {})}")
    elif kind == "user":
        content = ev["message"].get("content")
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_result":
                colour = RED if b.get("is_error") else DIM
                body = show_result(b.get("content"), limit)
                print(f"{colour}  ⎿ " + body.replace("\n", "\n    ") + f"{RESET}\n")
    elif kind == "result":
        print(f"{YELLOW}── done: {ev.get('subtype')} · {ev.get('num_turns')} turns · "
              f"${ev.get('total_cost_usd') or 0:.2f} · {round((ev.get('duration_ms') or 0) / 60000)} min{RESET}")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit(__doc__)
    path = Path(args[0])
    path = path / "transcript.jsonl" if path.is_dir() else path
    limit = 0 if "--full" in sys.argv else 12
    while not path.exists():
        time.sleep(1)
    with path.open(encoding="utf-8") as f:
        buf = ""
        while True:
            line = f.readline()
            if not line:
                time.sleep(0.5)
                continue
            buf += line
            if not buf.endswith("\n"):
                continue
            try:
                ev = json.loads(buf)
            except json.JSONDecodeError:
                buf = ""
                continue
            buf = ""
            render(ev, limit)
            sys.stdout.flush()
            if ev.get("type") == "result":
                break


if __name__ == "__main__":
    main()
