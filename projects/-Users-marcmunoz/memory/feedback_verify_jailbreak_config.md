---
name: verify_jailbreak_config
description: Verify live Jailbreak config before answering questions about model, hooks, MCP, or loaded instructions.
type: feedback
---

Before answering questions about Jailbreak runtime config, verify live state from the current config/source instead of relying on old MEMORY.md snapshots.

**Why:** Marc noticed the memory had stale Jailbreak config details. Frozen notes like model defaults, loaded instruction files, hooks, or MCP state can drift as the harness changes.

**How to apply:** For Jailbreak config/model/hook/MCP questions, read `/Users/marcmunoz/.jailbreak/settings.json` and, when relevant, check the running CLI/version or source references before stating what is active. Treat older memory entries about runtime config as historical context only.
