#!/usr/bin/env python3
"""Copy the draft_v2 text from migration 020 into _FALLBACK_PROMPTS['draft_v2'] (prompt_manager.py). Idempotent."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
Q = chr(34) * 3
m = (ROOT / "gateway/src/infrastructure/database/migrations/020_seed_draft_v2_prompt.ts").read_text(encoding="utf-8")
sysp = re.search(r"system_prompt: `(.*?)`,\n", m, re.S).group(1)
usr = re.search(r"user_prompt_template: `(.*?)`,\n", m, re.S).group(1)
assert chr(92) not in sysp + usr and Q not in sysp + usr
p = ROOT / "ai-engine/src/infrastructure/llm/prompt_manager.py"
s = p.read_text(encoding="utf-8")
block = '    "draft_v2": {\n        "system_prompt": ' + Q + sysp + Q + ',\n        "user_prompt_template": ' + Q + usr + Q + "\n    }\n"
s = re.sub(r'    "draft_v2": \{.*?\n    \}\n', "", s, flags=re.S)
s = re.sub(r"\n    \},?\n\}\n\nclass PromptManager", lambda _m: "\n    },\n" + block + "}\n\nclass PromptManager", s, count=1)
p.write_text(s, encoding="utf-8")
