#!/usr/bin/env python3
"""Stand-in for the Claude Code CLI: speaks stream-json, counts its own turns."""
import json
import sys


def emit(event):
    print(json.dumps(event), flush=True)


turn = 0
for line in sys.stdin:
    turn += 1
    text = json.loads(line)["message"]["content"][-1]["text"]
    if "fail" in text:
        emit({"type": "result", "is_error": True, "result": "Not logged in"})
        continue
    for piece in ("press ", "cmd+t\n", f'say "turn {turn}"'):
        emit({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}}})
    emit({"type": "result", "is_error": False, "stop_reason": "end_turn"})
