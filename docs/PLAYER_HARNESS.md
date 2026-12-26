# Player harness, revision 6

The default OpenCode agent is `factorio`. Its system prompt replaces the generic
coding prompt while retaining project rules. Gameplay uses typed MCP tools; shell,
source edits and generic mutation tools are hidden by the project plugin. Select
`factorio-repair` explicitly for source maintenance. The selected model is preserved.
The provider's Jinja template is unchanged: provider-specific tool formatting must
not be guessed from model names.

## Installation and upgrade

Requires Python 3.11+, OpenCode 2.6.7 and the existing MasterGoal plugin.
Node/npm install the optional supervisor dependencies; Node 24 is the development
test runtime, not a prerequisite for registering the Python game MCP server.
With the goal stopped, checkpoint and confirm that the save finished, then stop only
this repository's server and viewer. Preserve runtime files and runner.local.json.

```cmd
git pull --ff-only origin main
python -m pip install -e ".[mcp]"
python runner.py setup
```

Setup first verifies the Python MCP handshake and required tool catalog, then migrates
the Factorio MCP entry to OpenCode 2's `mcp.servers` format. It preserves JSONC comments, other servers,
providers and global MasterGoal configuration; a local ignored backup is written.
It enables native typed tools (`codemode: false`), the legacy MCP handshake and an
explicit repository working directory. It then attempts pinned plugin dependency
installation. A dependency warning does not erase the verified MCP configuration.
Run `opencode mcp list` here and confirm factorio is connected before starting the goal.
Comments outside replaced MCP/default-agent values are preserved; the original is backed up.
Restart OpenCode to discover the agent/plugin and reload the saved goal:

```text
/goal forever goal.md
```

The first tool starts/resumes the isolated world and calls the tested watch connection
path. Existing worlds are not reset. A revision mismatch requires a saved server
restart; it cannot hot-replace Lua in a running save. To adjust the follower camera:
`python runner.py follow --zoom 2`.

## Execution contract

- One character executor lock. Work orders persist immutable intent and each action
  ID before mutation. Waiting orders resume using the same receipts; uncertain results
  block for reconciliation. A second active work order is rejected.
- Completion requires inventory, technology, entity status, launch, or transferred
  quantity evidence. A transfer receipt remains valid if its machine consumed the
  fuel. It does not prove that the machine produced output.
- Supply/collect macros execute approach + transfer + measured quantity validation.
  General work orders compose mining, crafting, placement, research and transfers.
- Live recipe expansion accounts for shared materials and explicit reservations.
  Locked, ambiguous, probabilistic and cyclic dependencies are reported instead of
  guessed. Machine recipes and fluids require real production infrastructure.
- Placement search is bounded; approach selects free positions around actual bounds.
  Spatial inspection reports observed belt/fluid edges and electric network IDs.
  Missing API telemetry is unknown. This is not a complete automatic factory router.
- Strict Lua argument validation rejects misspellings such as mine.max_ticks before
  writing a receipt. The mining parameter is ticks.

## OpenCode supervision

The project plugin uses the pinned SDK's context, compaction and tool hooks. Eight
investigation reads or 90 seconds of investigation trigger recovery guidance and
restrict further research. Two identical failures block another attempt even with a
changed action ID. Counters persist outside conversation context. Successful actions
reset investigation budgets; this is not a claim of a verified milestone.

The primary agent has 32 model steps per turn, allowing MasterGoal to schedule
its next continuation. Model generation receives a 3,072-token output ceiling. A
60-second host timer interrupts an overdue model request only when no tool is active.
It records a reconciliation message and pauses; it deliberately does not create a
second autonomous scheduler or resume a user-stopped goal. Resume after checking the
provider/job state. A provider may ignore token options; the host timer is separate.
Tools have their own bounded waits; world startup may take longer than gameplay.

`factorio-researcher` is a four-step web-only helper for a specific unknown. It cannot
move the character or modify source. Gameplay can continue while its lookup runs.
Search results are hypotheses until tested against live state.

## Viewer and public commentary

`game_public_status` supplies objective, current action, blocker and measured outcome.
A mod GUI panel is updated during follow mode with position, job and research. Optional
chat messages are rate-limited. Public summaries only: no hidden reasoning is captured
or forwarded. Automatic action labels preserve the current objective. The panel and
ordinary minimap/research flags still require visual confirmation in the Steam client.

## Review of the uploaded session

Reviewed main commit d76c3e924e68849d30b9a468da794396400a7f5b before building this update.
It adds progress/lesson records and runtime logs; it does not change Python/Lua source.
Those files are preserved. The mine.max_ticks failure is covered by a regression test.
The recorded offshore-pump location is session evidence, not a universal layout.
The proposed long steam-pipe route is an unverified plan; use live material costs and
compare electrical distribution before committing it. The unresolved craft trigger
must be measured; no research grant or rule bypass was added.

## Validation boundary

Python tests execute real bridge Lua against mocked Factorio objects. Node tests load
the real OpenCode SDK adapter against a simulated host and exercise budget persistence,
MCP result parsing, JSONC migration, session isolation and cleanup. These checks do not
prove real OpenCode scheduling, Steam rendering or end-to-end rocket completion.

Remaining live gates: cold start/viewer reconnect; visible HUD/follower; recipe and
trigger mechanics; blocked path recovery; interrupted work-order resume; save/restart;
powered lab and automated science; full rocket run. Use the same save and provider
settings when comparing time and tokens per verified milestone. No speedup multiplier
or universal bug-free guarantee is claimed.

Primary API references reviewed for this revision:
- https://opencode.ai/docs/agents/
- https://opencode.ai/docs/mcp-servers/
- https://opencode.ai/docs/tools/
- https://opencode.ai/docs/plugins/
- https://lua-api.factorio.com/latest/concepts/GameViewSettings.html
- https://lua-api.factorio.com/latest/classes/LuaEntity.html

## Revision 6: feedback and context pressure

The uploaded gameplay transcript showed eight-step turn endings, not evidence of
context-window compaction. The player now has 32 steps per turn. The repeated goal
is 1,027 characters (previously 3,880), with long-lived procedure in the agent/skill.
Three-line handoffs replace repeated session retrospectives. This reduces avoidable
context growth; it does not disable needed context compaction or increase model capacity.

Work-order calls keep full plans/results on disk and return compact evidence. A job
can wait up to 30 seconds within the order's 35-second call budget, avoiding repeated
five-second model round trips. game_wait_for_change checks live state every 0.5 seconds
for up to 10 seconds and returns on changed inventory, position, health, job, research,
launches or production counters. It performs no mutation or autonomous scheduling.
Network/RCON latency adds to the polling interval; this is bounded feedback, not a
hard-real-time guarantee or a continuous inbound event stream.

Abandoning an order now reports abandoned rather than blocked; recovery for different
order IDs no longer shares the same failed-call fingerprint. This resolves the false
repeat-abandon rejection shown in the transcript.

Factorio's get_entity_by_unit_number only resolves prototypes carrying the corresponding
flag. Revision 6 caches observed/built LuaEntity references and recovers older runner
builds through immutable build receipts. Identity, surface, charting and reach guards
remain enforced. Inspect/scan can register an existing charted entity. No prototype
flags or gameplay rules are changed. API reference:
https://lua-api.factorio.com/latest/classes/LuaGameScript.html#get_entity_by_unit_number

Upgrade: stop the goal, cancel the current character job, request a checkpoint and
confirm it finished before shutting down this repository's Factorio server/viewer.
Pull main and restart OpenCode; restart the existing world to load revision 6. Reload
`/goal forever goal.md` so MasterGoal saves the shorter prompt. Keep runtime and saves.
