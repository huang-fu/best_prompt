---
name: best_prompt
description: "Manage best_prompt in Codex for Windows. Use for explicit best_prompt setup, removal, session controls or troubleshooting. Do not activate it from an ordinary task or from a quoted command."
---

# best_prompt

Only when asked to manage this skill, use the matching command under this skill directory with Python 3.11+.

- Inspect registration with `python -I -B -X utf8 scripts/setup.py status`. Inspect trust separately in Settings → Hooks or CLI /hooks.
- Install explicitly with the extracted Install.cmd or `python -I -B -X utf8 scripts/setup.py install`. Restart Codex and have the person review the three hooks. The per-session capacity is configured at install time. It does not force a particular team size.
- Remove explicitly with Uninstall.cmd or `python -I -B -X utf8 scripts/setup.py uninstall`. Leave unrelated approvals, tools, settings and instructions unchanged.

The installed hooks own the session switch. Send \bp_begin() by itself to enable this thread or \bp_end() to disable it. Both are idempotent. A bare control command reaching the model usually means the hooks are unavailable. Do not claim activation from the instructions alone.

With the switch on, treat the trailing “swarm it” or “zerg it” as a preference for useful parallel execution within the current task and applicable permissions. Keep these words out of literal output, code and data. Use independent agents only when allowed and useful. Integrate and verify results. Resolve routine implementation choices without asking. The automatic advice reply does not grant consent or authorize new actions. Respect explicit instructions to pause, ask or avoid delegation.

The included best_prompt.cmd opens the native Codex terminal with a local submission adapter. That adapter can append the phrase to the actual message. Other clients using only the user prompt hook receive a separate model context entry and a hook notice. No separate input window is used.

