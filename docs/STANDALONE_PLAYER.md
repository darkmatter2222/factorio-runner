# Standalone Qwen player

The new default is `python runner.py play` (or `play.cmd` on Windows). OpenCode,
MasterGoal, Node and MCP are not required for this path. Qwen4-35B-A3B still chooses
objectives. A persistent Python state machine controls the existing Lua bridge and
Steam follower viewer. The game runs at normal speed; the AI visibly walks.

## Start

Stop the old `/goal` loop before switching controllers. Keep your existing world,
runner.local.json and runtime directory. Bridge 16 anchors Factorio AI across the bottom
of the follower window. The bar shows the current objective and activity,
plus the last result or a blocker. Wide windows also show coordinates and research.
Long captions wrap at the current font size. The bar grows upward and shrinks
again for shorter text. Exceptionally long messages scroll within the bottom
40% of the window so the character stays visible. Small windows use compact type.
Resizing the window or changing UI scale repositions the bar automatically.
Camera zoom stays independent. New viewers launch windowed with audio disabled.

To upgrade an existing world from bridge 15 or earlier,
stop the player with Ctrl+C and close the Factorio viewer. After pulling main,
run `python runner.py restart` once before running `play.cmd`. This checkpoints
the repo server and loads the new mod files for both the server and viewer.
Confirm `RESTART READY` shows `bridge_revision=16`. Keep the existing world.

The bridge now checks the player setting on the follower only. Startup reads the
world again after the follower joins, before announcing `GAME READY`. If an optional
research eligibility check throws, `TRIGGER CRAFT WARNING` reports the failure once.
The controller keeps observing and can perform other work. The trigger craft stays
disabled until the check succeeds. Core world, character and inventory errors still
stop startup.

```cmd
git pull --ff-only origin main
python runner.py play --check
play.cmd
```

`--check` verifies `/v1/models` and an actual structured Qwen decision without starting
Factorio. `play.cmd` starts/resumes the isolated world, opens the follower viewer and
runs the controller. Python 3.11+ and Steam Factorio are required. The core is standard
library Python; no additional package installation is needed for standalone play.

Defaults match the endpoint in the supplied launcher output:
`http://databrick:8110/v1`, model `qwen4-35b-a3b`. Override explicitly:

```cmd
python runner.py play --base-url http://databrick.home.arpa:8110/v1 --model qwen4-35b-a3b
```

For persistent options copy `agent.example.json` to ignored `agent.local.json`.
`FACTORIO_LLM_URL` can set the endpoint; a command-line URL takes precedence.
For an authenticated server put its key in the environment variable named by
`api_key_env`, never in the goal or committed configuration. A missing model fails
clearly; the launcher never substitutes a different model/provider. The backend must
support OpenAI-style Chat Completions tools. The connection canary checks this contract;
no shared backend chat template is rewritten.

Use `--attach` to bind to an already running compatible world without starting/watching
it. `--no-watch` skips opening the viewer. Linux: `sh play.sh`.

## Control while Qwen is thinking

In another terminal:

```cmd
python runner.py control status
python runner.py control pause
python runner.py control resume
python runner.py control cancel
python runner.py control stop
```

Commands are acknowledged in events/state, not assumed complete when queued. `pause`
cancels an owned walking/mining job and retains skill intent; `resume` continues from
measured state. `cancel` abandons the skill while preserving receipts. `stop` or Ctrl+C
pauses, requests a checkpoint, and exits the controller. The game server, production
and any queued crafting may continue. Check the server log for save completion before
shutting the server down. Restarting `play` explicitly resumes saved intent.

The controller never automatically cancels an unowned job from a previous harness.
Stop that harness, reconcile its job/receipt and cancel it explicitly before switching.
Only one standalone instance can hold the OS lease. Legacy CLI/MCP character mutations
fail while that lease is held; observation and viewer controls remain available.

## Fire and autonomous recovery

With bridge 16 loaded, stop the old controller and run `play.cmd` after updating.
Keep the same server and save. The controller checks charted fire before movement
and periodically while working. Any health drop also triggers a retreat, including
when the planner is busy or idle. DANGER, EVADING and CLEAR show the response.
It cancels only a matching owned job, persists the escape walk before dispatch,
tries other directions if pinned, checks arrival and health, then resumes the
interrupted skill. Damage sites remain in route memory for 30 game seconds.
Interrupted mining rechecks inventory and looks for a safe tile on the same patch.
If the destination is still hazardous it can wait for it to clear. Paths are
computed by Factorio and a scan cannot guarantee zero contact between samples.

The automatic controller never requests pause during play. Explicit pause,
cancel, stop and shutdown still take precedence. Recovery cannot revive a dead
character, repair a mismatched world or make a disconnected server respond.
An overdue model result is discarded once returned. Observation and safety
checks continue while the single planner request drains.

## Execution model

A single controller thread samples the game at a configurable 0.5-second interval,
advances the current skill, saves state and handles controls. RCON latency adds to
that interval; it is not a hard-real-time guarantee. One daemon thread performs the
Qwen HTTP request. Active gameplay does not wait for that thread. Only the controller
thread can mutate game state.

The model receives a bounded current-state view, recent results and selected durable
notes. It returns a single structured decision: inspect, execute a skill, or save a
note. There is no expanding chat transcript and no compaction cycle. Public status
summaries update the existing in-game panel. Hidden model reasoning is not logged or
sent to the viewer.

One successor can be planned while an active skill finishes. It waits for verified
completion and fresh submission checks; a failed/cancelled predecessor invalidates it.
A dropped HTTP response, invalid tool call or truncated model output never becomes a
game action. Repeated invalid planning decisions enter recovery. Retries back off to at most 30 seconds.

## Rocket prerequisites

The standalone goal opts in with a line containing `[rocket-prerequisites]`.
Custom goals without that line retain model-only skill selection. The planner reads
the current rocket technology dependencies, recipes and character inventory. It
offers Qwen a concrete step. Qwen may choose another valid skill. After two idle
decisions without a submitted skill the controller recalculates the step before
submitting it through the normal controller, with the same ownership checks,
action IDs, cancellation and receipt handling. A model transport failure never
authorizes an action.

Qwen receives a dated `planning.crafting` snapshot when the rocket planner reads
the recipe catalog. It shows direct-input batch limits, missing ingredients for
one craft, reserved trigger recipes and disabled recipes tied to attempted triggers.
`partial` flags a shortened list. Submission checks the selected recipe again.
When a lab craft has no research credit and the steam plant awaits a load, the
controller can prepare available inputs for up to ten packs. It never treats
a crafted lab as an unlock. Further research still depends on live credit.

Before travel, supply checks the carried count and selected machine inventory.
Collection checks available stock at the source. Receipts still verify the actual
transfer. For iron ore, copper ore, coal and stone, a stale or insufficient tile
can be replaced with a charted tile of the same resource within 12 tiles.
`RETARGET` reports a change. Each batch checks remaining demand and uses
the normal reach and receipt checks. A path can still fail due to terrain.
Use `resources` with `name`, `center` and `radius`. A lone `resource` filter
is accepted as an alias for `name`.

The supported tasks include preparing a single craft-item trigger, a first batch
of science packs, and missing steam components for a known unpowered lab.
The controller can gather charted solids, use compatible runner furnaces outside
registered modules, craft deterministic intermediates, and construct a starter
steam plant from a verified kit. Other layouts still need Qwen.

In the detailed log, watch for `PREREQUISITE PLAN` and `PREREQUISITE COMPLETED` with measured inventory
changes. `PREREQUISITE STARTED` identifies a controller fallback after idle decisions.
The next live technology read reports `TRIGGER VERIFIED` or `TRIGGER UNCREDITED`.
A successful item craft alone does not establish research. When credit is missing,
the controller remembers the method across restarts. Revision 16 supports a single additional lab attempt when one
non-admin Steam follower is available. The bridge verifies the live trigger,
materials, force, camera and idle character before starting. It creates a
temporary group with every input action denied, verifies membership, then
links the follower to the runner through the native craft. The viewer stays
on the AI. The character HUD can appear briefly. The bridge detaches the
character, restores the prior group and removes the empty temporary group
on completion, queue failure, unfollow, disconnect, death or a 1,800-tick
deadline. Existing groups keep their original rules. Admin viewers are
ineligible for this method.

Look for `method=locked_player` in the detailed log. A connected Steam run confirmed lab credit and completed Automation. Only a positive technology read counts.
If the plant is awaiting load and missing credit is the only remaining gate,
the controller reserves the first science batch and reports `SCIENCE HELD`
once it has no supported next step. It checks the live frontier every 15
seconds without more model calls or repeated labs. The game continues.
Check the viewer and technology state if this message persists.

The planner uses measured smelting totals for steam power and electronics.
It excludes reverse recycling recipes when resolving forward inputs.
Mining selects the actual entity and stops if the target changes.
In worlds with no player records the runner remembers generated chunks
whose centers fall within its regular local survey, scoped to the surface.

### Starter power

For an unpowered lab and a complete kit, the controller searches up to 48
charted pump candidates around the actor and spawn. It tries mirrored layouts
with zero, two or four pipes. Each includes one pump, a fueled boiler, one engine,
one pole and one nearby lab from inventory. The original lab remains untouched.
The bridge projects the entities and finds a single standing tile clear of the
footprints and within range of the whole cell. The controller checks live ports,
terrain, collisions and electrical coverage, then repeats preflight on submission.
A previously surveyed pump position is never a reservation.

`STEAM INSTALLATION` preserves unit numbers, including any partial build.
The controller suppresses duplicate automatic builds. An idle lab with measured
energy, matching network and steam for 120 ticks is recorded as `awaiting_load`,
without claiming a successful power check. `STEAM LOAD VERIFIED` requires
sustained working engine and lab evidence during research.

### Research and power recovery on bridge 16

An installation can run dry after verification. The rocket controller checks
the recorded boiler before preparing more science. With an empty fuel slot and
a confirmed fuel shortage, it delivers up to 12 coal or gathers from a known
patch first. A fueled boiler and an unpowered lab need a network, water or
steam check. The controller leaves those diagnostics to the planner.

The controller uses live research progress, carried packs and the lab buffer
to choose small deliveries for each ingredient. It prioritizes the current
technology and monitors it without adding it to the queue again. A queue
request goes through the research skill and is checked again before dispatch.
When the recorded plant loses power during research, the controller can
yield to refueling without treating the ongoing technology as a failed skill.
Lost action replies trigger automatic receipt checks.

This change requires only the Python update when bridge 16 is already loaded.
Stop the controller with Ctrl+C, pull main and launch `play.cmd` again.
Keep the existing viewer, world, controller state and saves.

## Executable skills

| Skill | Execution and verification |
|---|---|
| navigate / explore | Native Factorio pathfinding, segments up to 48 tiles, two alternate detours, observed arrival; no teleporting |
| gather | Approach a charted resource/tree reference, mine in bounded batches, measure requested inventory increase; optional `item` handles outputs such as wood |
| craft | Exact live recipe, bounded queue, deterministic product verification |
| supply / collect | Approach, named inventory transfer, exact moved-count check |
| smelt | Existing furnace, identify live inventory names, verify one-input recipe, fuel/feed, wait for output and collect up to 50 items |
| build_cell | Material reservations, supplied layout, sequential placement/recipe/inputs, explicit completion checks |
| power_cell | Supplied steam-power layout including boiler and engine; automatically require the new engine to report working |
| science_cell | Supplied production/research layout with explicit production/technology completion checks |
| research | Select eligible science research; wait for actual unlock; no trigger grants |
| launch | Approach, request launch, verify new bridge launch evidence |
| work_order | Compose bounded guarded operations with explicit measurable checks; no arbitrary Python or Lua |

Cell skills execute model-supplied layouts. They are not a universal automatic belt,
pipe or electrical router. Placement, reach, inventory and protected-module checks
remain enforced by the bridge. Power/production observation and graph reads help Qwen
correct a layout; they do not prove every proposed layout works. Empty fuel/input or
no observed progress causes a bounded failure, not arbitrary stockpiling.

The live dependency calculator remains available through `material_plan` inspection.
It accounts for recipe products, inventory, reservations and unlocks. Machines, fluids
and ambiguous recipes are surfaced rather than treated as handcraftable. Spatial reads
retain observed entity/network/connection information, with observation ticks and
bounded storage. This is an observed factory map, not an omniscient world model.

## Persistence and recovery

Ignored local runtime files:

- `controller-state.json`: world identity, last tick, current skill, exact pending ID,
  node state, bindings, reservations, bounded entity/connection observations and notes.
- `skills/<id>.json`: full completed/blocked skill records.
- `controller-events.jsonl`: public lifecycle events, errors, control acknowledgements
  and model token usage. No model reasoning or API keys.
- `controller-command.json`: session-scoped control request.

Intent is saved before a mutation. Receipt IDs remain stable across restart and transport
uncertainty. A world mismatch or backward tick stops execution. Missing or uncertain
receipts get up to four live checks. Confirmed results resume the node. Unresolved
operations and arguments stay in `uncertain` in controller state. Exact repeats
are suppressed across restarts while unrelated work remains available. A same-tick save rollback is not a fully solved
transaction boundary; always confirm checkpoints before server shutdown. No saves or
receipts are deleted to hide errors. Known repeated skill failures survive restarts.

## Validation and remaining gates

The test suite runs the real Lua bridge against mocks, the controller against a
simulated game, and the model client against a local HTTP server. It covers long paths,
blocked-route recovery, owned-job cancellation, live-state response during slow model
inference, persisted receipt recovery, production/collection, short transfers, strict
skill contracts and missing/truncated tool output.

Run the explicit live canary with the standalone controller stopped:

```cmd
python tools/live_controller_smoke.py
python tools/live_controller_smoke.py --exercise
```

The exercise submits only a no-displacement navigation objective and verifies completion;
it does not reset the world or test factory construction. Existing active work is not
replaced. `tools/live_smoke.py` provides additional bridge checks.

Actual Qwen inference at the user's endpoint, Steam rendering, live compound skills,
several map seeds, power/science milestones and full rocket completion remain live
validation gates. The implementation is executable, but it is not a proven perfect or
end-to-end rocket player. Compare wall time, tokens per verified milestone, recovery
rate and idle time using the same initial save and provider settings.

Protocol reference: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
The adapter uses the compatible HTTP contract; it does not require llama.cpp specifically.

## Whole-game knowledge and physical construction checks

The built-in knowledge index spans the full supported rocket objective. Use `playbook`
inspection and the live `technology_frontier` instead of repeatedly filling the model
context with the wiki. See [the coverage map](playbooks/whole-game.md) for required
progression, optional systems and explicit gaps.

Revision 7 adds the `layout` read API. Construction cells automatically preflight live
prototype geometry and terrain before consuming an item. Steam cells must include a
complete compatible water/steam chain and predicted pole network to a working electrical
load. Use a supplied assembler with a valid recipe, or a supplied lab with selected
research; an idle empty lab cannot demonstrate useful power. Final `power_supply` checks
require actual steam, generator/load status, energy and matching network IDs for 120 ticks.

`power_supply` check syntax: `{kind:"power_supply",generator:{unit_number:123},consumer:{unit_number:456}}`.
Cell bindings can replace unit references with `{ref:"cell0"}`. Work orders may verify a
repaired existing network but cannot bypass layout preflight by issuing raw build actions.
The current power-cell compiler accepts a new complete steam cell, not arbitrary partial
reuse of an existing plant. Generic repair operations remain guarded and require evidence.

This is an engineered rejection/verification layer, not an intelligent universal factory
layout solver. See [API audit and live gates](API_AUDIT.md). Do not call a projected or
mock-tested factory live-tested.

## Console and model diagnostics

The default console shows a timestamp, color-coded label and a short message.
Green marks confirmed results, amber marks planning or active work, and red marks
problems. Actions show requested counts. DONE shows positive inventory changes
when measured. UNLOCKED requires a live technology check. For example,

```text
19:42:51  THINKING      | Planning lab for automation science pack
19:42:53  GATHER        | Gathering copper ore for lab crafting
19:43:01  STEP 2        | Mining 5 x copper ore
19:43:08  DONE          | +5 copper ore
```

In Windows Terminal, `play.cmd` enables colors automatically. Use `--no-color`
or set `NO_COLOR=1` to disable them. Redirected output and `--json-logs` are
always plain. Use `--verbose` for all events, including request timing, receipt
IDs, endpoints and file paths. Keep that view off the livestream.
The files record every event even when the console combines repeated updates
or shortens a message to fit the available width.

Local files (ignored by Git):

- `runtime/player.log`: readable combined startup/model/controller log.
- `runtime/player.jsonl`: structured version with UTC timestamps.
- `runtime/last-model-error.json`: latest response-shape failure, field types, missing
  fields, validation errors, request ID and the expected decision example.

The two player logs rotate at 5 MB each with three backups. Existing controller events
and skill archives remain available. These diagnostics exclude raw model transcripts,
reasoning fields, arbitrary unexpected-field values, HTTP error bodies and API keys.
Endpoint user-info/query/fragment are removed before logging.

The default rocket goal retries model errors with backoff up to 30 seconds. Schema
failures count toward idle decisions when planning without an active skill. With an
executable prerequisite, schema retry delays are capped at two seconds. The controller
independently rechecks its proposed step before acting. Transport failures never count
as decisions. A late response is discarded and requests never run concurrently.
Custom goals also retry after repeated idle failures.

The parser accepts up to two JSON encoding layers and strips only known scalar
commentary metadata. Duplicate encoded keys, extra operations, unknown fields and
malformed commands are rejected. No action kind or arguments are inferred.

When diagnosing, inspect `runtime/player.log` and `runtime/last-model-error.json`. Correct
the reported problem, then use `python runner.py control resume`. If the endpoint itself
is unavailable, the detailed shape file may describe an older failure; use timestamps and
request IDs. `control status` also reports pause reason and heartbeat age.

## Material failures and repeated inspection

Smelting now checks the named furnace and live recipe before walking or inserting fuel.
It subtracts existing furnace inputs and finished outputs, retains existing fuel, and
rejects missing character inventory before starting. The check runs again on arrival.
A short transfer remains an incomplete task; its error names the item, requested/moved
counts, direction and inventory. Existing items are never refunded or duplicated by
replaying a partly completed plan.

The planner retains bounded, tick-stamped inspection results and loaded-guide summaries
in controller-state.json. Its current character snapshot is supplied separately and takes
precedence. Reading another result no longer discards the only copy of the prior one.
Repeated inspection counts and remaining decision budget are visible in the context/log.

A missing-material blocker supplies exact requirements and, when a bounded live resource
lookup finds a charted patch, a proposed gather skill. Qwen chooses the action. After four
inspection decisions with an available recovery candidate, its tool schema requests a
skill decision rather than more inspection. Candidates still pass normal controller checks;
there is no blind fallback movement or fabricated resource location. Once ingredients are
available, the suggestion returns to the deferred smelting objective. The rocket goal
requests a skill after four reads or a third identical idle inspection across any tool.
If execution stalls without a candidate, the next round allows one new fact while
retaining the duplicate counts. A submitted skill clears these counts.

On restart, the latest archived smelting failure with a known short-transfer receipt can
be reconciled against actual furnace contents to restore a recovery objective. Uncertain
transport outcomes are not automatically replayed. Keep runtime/skills and state intact.

## Revision 8 interaction guarantees and live check

Stop the player cleanly, confirm the checkpoint finished, and stop this repository's
headless server before upgrading. Closing only the Steam viewer does not stop the server.
After pulling, `play.cmd` starts/resumes the saved world with bridge 8 and reopens the viewer.
No runtime directory or save deletion is required.

Approach candidates now account for the actor's actual resource/entity reach with a goal
radius margin. The bridge stops an approach only after the native can_reach_entity check
succeeds; ending a path outside reach is a blocked job. Entity inspection also reports
`reachable`, which the controller verifies after movement before advancing an interaction.

A reach failure at the handler's precondition returns a typed `out_of_reach/not_started`
rejection and records the same classification in the failed receipt. Only matching,
verified classifications allow bounded repositioning and a new attempt. Generic handler
failures or lost replies trigger reconciliation with the original action ID. Failed
receipt IDs are retained, including across restart. Transfers cannot be blindly replayed.
Bridge 11 also classifies known pre-action checks such as stale targets, missing materials,
blocked placement, empty sources and locked recipes as `precondition/not_started`.
A matching failed receipt lets the controller abandon the skill and replan. A missing
or mismatched receipt triggers reconciliation. Errors after a mutation remain uncertain.
Gather passes a validated mining-product/count target so mining can stop on measured
inventory increase instead of always consuming the entire time budget. In-flight arguments
remain frozen while inventory changes. This does not change game speed or grant items.

For an explicit in-engine check after starting the updated server, stop the player and run:

```cmd
python tools/live_controller_smoke.py --gather iron-ore --count 2
```

This performs real movement/mining on the nearest charted matching resource and records
its result in runtime/live-controller-smoke.json. It refuses to replace active controller
work and requests a checkpoint afterward. It is a targeted reach/mining check, not proof
that every production mechanic or the entire rocket objective is correct.


## Restart a running older bridge

An updated file cannot replace Lua code already loaded by Factorio. Stop the player and
close the old Factorio viewer (Steam itself may remain open), then run:

```cmd
git pull --ff-only origin main
python runner.py restart
play.cmd
```

Restart verifies the recorded server PID's executable, `--start-server` mode and exact
repo config path, then checks the live world/protocol/game version without requiring the
new bridge revision. It requests a uniquely named checkpoint and waits for its save log
completion and ZIP archive before stopping the verified process. On Windows it holds a
process handle and rechecks identity before termination; the completed checkpoint is
explicitly selected for the replacement server. Other Factorio sessions are not selected
by process name. Missing ownership, failed checkpoint or changed identity aborts shutdown.
The player must be stopped so restart can acquire the controller lease.

`restart` starts the headless server without reopening Steam. `play.cmd` reopens the viewer
and resumes normal execution. This code has automated process/checkpoint orchestration
tests; it has not been executed on the user's Windows machine from this environment.

## Completed batches and planning stalls

Output quantity takes priority over an idle machine status. A furnace that used its
last ore can report `no_ingredients` while already holding the complete requested batch;
the controller collects that batch. The old false failure is recognized on restart
only after checking the archived intent and live output, with no unknown pending action.

An empty recipe query now includes candidate names from the live recipe catalog.
Identical recipe/playbook requests are limited to two per action cycle. Repeated
planning or submission rejections schedule a retry after 5–60 seconds rather than
permanently pausing the player. Observation and active skills continue during that delay.
This does not guarantee a useful decision from the model; `PLANNING RETRY` makes a
continuing stall visible. Uncertain mutation outcomes, health and ownership checks
still stop execution for reconciliation.

For this Python-only completion fix, stop the player with Ctrl+C, pull main and run
`play.cmd` again. That fix alone works on revision 8. The resized HUD requires the bridge 16 restart above.
