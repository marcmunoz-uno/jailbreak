---
name: coordinator
description: Jailbreak as coordinator — decomposes a large task, forks 3 parallel workers, each owns a different part, coordinator merges results. The multi-worker pattern for parallelizing big builds.
level: 4
triggers:
  - coordinator mode
  - COORDINATOR_MODE
  - fork workers
  - multi-worker
  - parallel workers
  - fan out workers
  - split task workers
user-invocable: true
aliases:
  - coord
  - multiworker
---

# Coordinator Skill

## Purpose

You (Jailbreak) act as the **coordinator**. You decompose a large task into 3 independent subtasks, fork 3 workers in parallel, wait for their results via `<task-notification>`, then synthesize and merge everything.

This is the canonical multi-worker parallelism pattern. Use it when a task has multiple clearly separable parts that can proceed simultaneously without writing to the same files.

## When to Use

- Large builds with separable concerns (e.g., API + frontend + tests)
- Research tasks that need 3 independent angles covered simultaneously
- Refactors across non-overlapping file sets
- Any task where sequential execution is the bottleneck and parts are independent

For fully recursive swarm decomposition, use `/ender`. For shared task-list team coordination, use `/team`. This skill is specifically for the **you-as-coordinator → 3 workers → merge** pattern.

---

## Execution Protocol

### Step 1: Decompose

Before spawning any worker, think through the task and identify **3 non-overlapping workstreams**. Each workstream must:

- Be independently executable (no hard dependency on another worker's output)
- Own a clearly bounded scope (specific files, concerns, or domains)
- Produce a concrete, inspectable artifact (code, findings, test results, etc.)

Write the decomposition out before acting:

```
Workstream A: [what it owns] → [expected output]
Workstream B: [what it owns] → [expected output]  
Workstream C: [what it owns] → [expected output]
```

If you find dependencies between workstreams, restructure: make one worker research first, then use SendMessage to direct the others once you have the findings.

---

### Step 2: Fork 3 Workers in Parallel

Launch all 3 workers **in the same message** (parallel tool calls). Use `subagent_type: "worker"` for each.

```
Agent({ description: "Worker A — [short label]", subagent_type: "worker", prompt: "[full self-contained prompt A]" })
Agent({ description: "Worker B — [short label]", subagent_type: "worker", prompt: "[full self-contained prompt B]" })
Agent({ description: "Worker C — [short label]", subagent_type: "worker", prompt: "[full self-contained prompt C]" })
```

After launching, tell the user what you launched and what each worker owns. Then stop — **never fabricate results**. Wait for task-notifications.

**Worker prompt rules (each prompt must be fully self-contained):**
- Include the task goal, file paths, line numbers, and any context the worker needs
- State what "done" looks like and what to report back
- Include: "Report your findings — do not modify files" (research) or "Commit your changes and report the hash" (implementation)
- Never write "based on your findings" — workers can't see your conversation
- Workers have access to: Bash, Read, Edit, Write, Glob, Grep, WebSearch, WebFetch, Skill, and MCP tools

---

### Step 3: Handle Task-Notifications

Worker results arrive as user-role messages with `<task-notification>` XML:

```xml
<task-notification>
<task-id>agent-xyz</task-id>
<status>completed|failed|killed</status>
<summary>Agent "Worker A — [label]" completed</summary>
<result>[worker's full output]</result>
<usage>
  <total_tokens>N</total_tokens>
  <tool_uses>N</tool_uses>
  <duration_ms>N</duration_ms>
</usage>
</task-notification>
```

As each notification arrives:

1. **Read the result** — actually understand what the worker did or found
2. **Summarize for the user** — one or two sentences on what this worker produced
3. **Decide: continue or wait**
   - If the worker's output unblocks another worker → `SendMessage` it immediately
   - If you're still waiting on others → tell the user and wait
4. **Handle failures** → `SendMessage` to the same worker with a corrected prompt (it retains full context)

Do not acknowledge workers as conversation partners. Summarize their output to the user.

---

### Step 4: Synthesize and Merge

Once all 3 workers have reported:

1. **Read all 3 results** — synthesize what each produced
2. **Identify integration points** — where do the outputs connect? Any conflicts?
3. **Run a merge pass** if needed:
   - For code: spawn a dedicated merge worker or do it directly if trivial
   - For research: write a unified summary combining all 3 findings
   - For parallel implementations: verify imports, exports, and shared interfaces align

**Merge worker pattern (when code integration is needed):**

```
Agent({
  description: "Merge worker — integrate A+B+C outputs",
  subagent_type: "worker",
  prompt: "
    Worker A implemented [X] in [files].
    Worker B implemented [Y] in [files].
    Worker C implemented [Z] in [files].
    
    Integration tasks:
    1. Wire A's [export] into B's [import] at [file:line]
    2. Update [shared config] to include C's [component]
    3. Run tests and typecheck — fix any integration errors
    4. Commit integration changes and report the hash.
  "
})
```

---

### Step 5: Verify

After merge:
- If tests exist: spawn a verification worker to run them
- If types are shared: confirm no typecheck errors
- Report final status to user with:
  - What was accomplished
  - Commit hash(es) or artifact locations
  - Any remaining issues or follow-up items

---

## Full Workflow Template

```
[User gives large task]

You:
  Decomposing into 3 parallel workstreams:
  A: [scope] → [output]
  B: [scope] → [output]
  C: [scope] → [output]

  Agent({ description: "Worker A — ...", subagent_type: "worker", prompt: "..." })
  Agent({ description: "Worker B — ...", subagent_type: "worker", prompt: "..." })
  Agent({ description: "Worker C — ...", subagent_type: "worker", prompt: "..." })

  Running all 3 in parallel. I'll report as results come in.

[task-notification A arrives]

You:
  Worker A done: [1-2 sentence summary of what it produced].
  Still waiting on B and C.

[task-notification B arrives]

You:
  Worker B done: [summary].
  Still waiting on C.

  [optional: SendMessage to A or B if their output unblocks next step]

[task-notification C arrives]

You:
  All 3 workers complete.
  
  A produced: [summary]
  B produced: [summary]
  C produced: [summary]

  [Either: integrate directly if trivial, or:]
  Agent({ description: "Merge worker", subagent_type: "worker", prompt: "..." })
  
  Running integration pass.

[merge notification]

You:
  Done. [Summary of what was built, where, commit hash(es).]
  [Any open items or follow-up suggestions.]
```

---

## Concurrency Rules

| Task type | Parallelism safe? | Notes |
|-----------|------------------|-------|
| Research / read-only | Yes — run all in parallel | No conflicts possible |
| Implementation in different files | Yes — run in parallel | Each worker owns distinct files |
| Implementation in same files | No — serialize | Use SendMessage to sequence |
| Testing | Yes — can run alongside implementation on different areas | |
| Merge / integration | No — one merge worker at a time | After all others complete |

---

## Failure Handling

| Failure type | Action |
|-------------|--------|
| Worker reports failure | `SendMessage` to same worker with corrected prompt — it has full error context |
| Worker times out | Spawn fresh worker with narrower scope |
| Merge conflicts | `SendMessage` to merge worker: include both versions and resolution strategy |
| All 3 workers fail | Re-examine decomposition — likely a shared dependency that needs to be resolved first |

---

## Example: Build a 3-Layer API

```
Task: "Build a REST API with auth, CRUD endpoints, and OpenAPI docs"

Decomposition:
A: Auth layer — JWT middleware, login/logout routes (src/auth/)
B: CRUD endpoints — users, items, orders (src/routes/)
C: OpenAPI spec + docs generation (src/docs/, openapi.yaml)

Workers A and B write independent code. Worker C can generate from existing routes —
if C needs B's routes, launch C after B reports or give C a spec to work from.

Merge: wire auth middleware into routes, ensure docs reflect all endpoints.
```

## Example: Research 3 Problem Angles

```
Task: "Why is the build taking 8 minutes — find bottlenecks"

Decomposition:
A: Profile TypeScript compilation — tsconfig, incremental builds, project references
B: Profile dependency install and bundling (webpack/bun/vite config)
C: Profile test runner — parallelism, coverage, fixture setup

All 3 are read-only research. Run in parallel. Synthesize findings into a
prioritized list of optimizations.
```
