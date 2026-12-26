# Revision 5 implementation

See [the player harness](PLAYER_HARNESS.md) for implemented controls and remaining live gates.
The roadmap below records the revision 4 design baseline.

# From coding assistant to Factorio controller

## Current boundary

The model chat template formats model-specific messages/tool calls. The OpenCode agent
system prompt selects behavior. Project skill/index files supply game knowledge. MasterGoal
forever mode replays the saved goal after a model turn finishes; it does not interrupt a
long turn. These are separate levers. Changing the Jinja template is not the first fix
for poor planning and risks breaking tool-call parsing.

Revision 4 implements live machine-blocker summaries, trigger definitions, explicit trigger
queue rejection, craft queue waits/partial receipts, compact briefing, observation-based
stall advice, a navigable game index, and bounded-investigation playbooks. These improve
the information/control boundary; they do not enforce a time limit on OpenCode reasoning.

## Next engineering layers and acceptance criteria

| Layer | Required implementation | Acceptance evidence |
|---|---|---|
| Dedicated gameplay agent | Project-scoped agent system prompt prioritizing game tools; development mode for repairs | Routine play uses documented tools without reading source; coding tools remain available in repair mode |
| Host progress supervisor | OpenCode 2 tool before/after/context hooks; session-scoped read/search budgets; bounded provider generation; explicit safe interrupt/reconcile | Repeated source reads or expired investigation enter recovery; never interrupt/replay a committed mutation blindly |
| Typed work-order executor | plan/preflight/execute/verify/recover states; deterministic material/geometry preconditions and postconditions | Mine/feed/smelt/collect and power-cell scenarios resume safely after faults |
| Spatial factory model | Typed entities/ports, belts, fluids, power networks, corridors and module ownership; incremental updates | Can identify a broken connection and repair without damaging working modules |
| Goal dependency planner | Live recipe/technology DAG, inventory reservations, prerequisites and bottleneck ranking | Chooses executable next work, distinguishes trigger vs science, avoids circular locked dependencies |
| Durable expert knowledge | Versioned playbooks/fixtures, source attribution, verified/hypothesis/contradicted labels | Known failures do not cause repeated research after compaction |
| Regression game suite | Fixed-seed saved scenarios, engine execution, fault injection, baseline comparison | Cold start, power, triggers, path blockage, shortages, reconnect, save/restart and full rocket runs pass |

MasterGoal's reviewed OpenCode 2 server already registers context, compaction and tool
execute.before/after hooks. Extend that integration deliberately; do not install a second
scheduler or assume a repo Python watchdog can interrupt an in-flight model request.
Budgets should bound one investigation and trigger recovery, not declare the game goal
finished. Normal crafting/mining waits and provider/network failures need distinct treatment.
Never apply global tool restrictions to unrelated coding projects.

## Search policy

Search when a precise unknown prevents a decision. Query live game data first, then one
version-matched primary source. Keep the claim + source + test, not the entire page.
While production runs, the single controller may do a bounded lookup. Do not simultaneously
issue competing character jobs. End the investigation with a test, a deferred issue or a
specific blocker; more search results alone are not progress.

## Measurement

Compare identical saves/seeds and model/provider settings. Record wall time to sustainable
iron, powered lab, automated science and rocket; tokens per completed milestone; repeated
failed actions; time since last verified milestone; and safe recovery success rate. Test
across compaction/restarts. Background item production and character movement alone must
not satisfy the milestone checks. A 100x/1000x improvement is a hypothesis until measured.
