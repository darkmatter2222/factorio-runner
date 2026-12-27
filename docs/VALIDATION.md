# Revision 16 engine regression

Use the official Linux headless Factorio 2.1.28 executable. From the repository root run

```sh
python -m unittest discover -s tests -v
python tools/headless_regression.py --binary /path/to/factorio/bin/x64/factorio --server
```

The first stage runs a 14,500-tick benchmark in a temporary world. Only the
test mod creates fixtures. It places a lab over copper and checks that the
real bridge mines exactly two ore with a duplicate command and leaves the
lab intact. A separate steam layout must power a radar and a lab. The radar then drains
the fuel and steam buffer. The character mines coal, walks to the station
and inserts fuel with a repeated receipt ID. The test requires a working
generator and powered radar again. The Python planner separately replays
the outage snapshot and must propose the same boiler transfer. An idle lab
can retain charge after the radar loses power. Real
smelting must unlock electronics and steam power. The last check distinguishes
producing a lab from obtaining native technology credit. On build 88205
the playerless lab craft returned **credit=false**. A passing fixture means
the bridge reported the actual result. It does not certify an unlock.

The optional `--server` stage uses a second temporary world, random loopback
ports, normal speed, the standard starter kit and no fixture mod. It exercises
eight controller skills, verifies material balance, takes a named checkpoint,
restarts the owned server and checks identity, inventory, the furnace and
the next live production prerequisite. Neither stage reads your local
configuration, game saves or model credentials. Omit `--server` for the
benchmark alone.

A separate longer 2.1.28 run completed 31 controller skills over three
checkpoint restarts. It produced 50 iron and 15 copper plates and crafted
one lab. The controller observed both early production unlocks, persisted
the missing lab credit and avoided a duplicate craft after restart. Scripted
skill requests and the built-in prerequisite planner drove this run.

A connected bridge 16 session verified the lab craft trigger and completed
Automation on a working lab. Its later outage is covered by
`tests/test_research_service.py`, including four remaining lab packs, a
previously verified plant, an existing technology and duplicate submission
prevention. These replay tests simulate the queue. They do not certify live
research recovery on a particular Steam save.

For a fresh viewer check, stop the controller, close the old viewer,
pull main, run `python runner.py restart`, then `play.cmd`. Check for bridge
16, one following non-admin viewer and a single `locked_player` lab craft.
Verify the follower cannot steer, spectator mode returns, permissions are
restored, and the live technology and recipe both unlock before counting
science progress. Record Qwen decisions, Steam rendering, powered lab
research and rocket launch separately. Do not infer these from a server test.

# Revision 15 wrapping follower HUD

The Lua tests check saved-frame replacement, bottom alignment, flexible label
height, the lab objective in a scaled split window and 240-byte status messages
from the controller. The mocks do not measure Factorio fonts. In the viewer,
check that a long objective wraps, the phase has bottom padding and the frame
shrinks when a short objective replaces it. Check overflow scrolling at high UI scale.

# Revision 14 livestream and manual crafting

Run `python -m unittest discover -s tests -v` with test extras. The console
tests cover color resets, redirection, diagnostic retention and narrow terminals.
Lua tests exercise saved-panel migration, scaling and long captions. A mock player
rejects crafts while in cutscene mode and exercises zero queued, queue exceptions,
camera failure after queueing, duplicate receipts, cleanup and disconnect.

For live verification, restart into bridge 16 and open `play.cmd`. Check a half-width
viewer and a maximized viewer. Confirm the bottom bar stays clear of the character
and the minimap. During a trigger craft, verify the camera remains on the runner,
the actual inventory changes and the technology is credited before claiming success.
The mock tests cannot certify Steam rendering or engine research attribution.

# Revision 13 shoreline and research regression

Run `python -m unittest discover -s tests -v` with test extras. The steam tests
project all four directions, both mirrors and three pipe lengths with simulated
prototypes through the real Lua bridge. They also exercise an occupied pump tile,
placement changes after planning, one shared build position, fuel transfer, partial
science stock, restart, working demand, camera restoration and disconnect cleanup.

An offline replay used copied controller state, recorded inventory and captured
217 recipes and 196 technologies. With simulated terrain, machinery and an
inspection-only planner, the controller built five entities, transferred fuel,
reported an idle lab as awaiting load and attempted one native lab craft.
The simulation deliberately withheld research credit. Live terrain, Steam camera
behavior, trigger credit, production and a rocket still require engine validation.

# Revision 11 follower and recovery checks

Run `python -m unittest discover -s tests -v` with the test extras installed.
Mocked Lua coverage includes the larger HUD, same-force follower eligibility,
disconnect cleanup, duplicate receipts, pre-action guards and charted pump sites.
Controller tests cover schema errors, repeated reads, real receipt checks against
a simulated bridge, inherited uncredited attempts and one survey across restarts.

An offline replay of a copied controller snapshot with 217 captured recipes and
196 technologies completed 16 simulated skills. It used representative inventory,
a simulated shore and an inspection-only planner. With credit deliberately withheld,
it attempted one associated lab craft, reported the lock and navigated to the survey
point. No private logs or save data are needed by the regression suite.

For live verification, stop the player, close the viewer, pull main, run
`python runner.py restart` and check for bridge revision 16. Start `play.cmd`.
Check the windowed muted camera, readable panel, live character movement and
the trigger outcome. In the detailed log, only `TRIGGER VERIFIED` confirms the research. Steam,
live Qwen, native trigger credit, a real power plant and a rocket still need a live run.

# Rocket prerequisite execution

206 tests passed. Python compilation and the standalone CLI help also passed.
The regression drives the real controller loop with an inspection-only model
double. It checks the two-decision fallback, gathering, smelting, handcrafting,
credit checks across restart, power preparation, science handoff, module exclusion,
paused/custom goals, rejection of trigger queueing and Qwen alternative selection.

A separate local replay used a copy of the supplied controller state and the captured
217 recipes and 196 technology definitions. With representative inventory and
simulated resource, furnace and character behavior, 15 skills completed through
one lab craft. The replay deliberately withheld research credit and the controller
reported the missing unlock. The original log showed a successful five-plate
extraction followed by 20 inspection decisions without another skill.

Factorio, the Windows viewer, the local Qwen endpoint, actual craft credit and
rocket completion were not exercised here. Those results predate revision 11.

# Completed output and planning recovery

197 Python/Lua/MCP tests passed, including eight new completion/recovery regressions.
The live uploaded logs confirmed bridge-8 restart, viewer connection and mining worked;
they also showed a furnace with five requested plates incorrectly blocked by
`no_ingredients`. The controller now checks the requested output before interpreting
idle status. A saved, known false failure is reconciled against live contents and
its failure counter contribution is retired once, without replaying uncertain actions.
Tests cover final-input consumption, idle statuses, real insufficient output,
restart collection, pending-action refusal, live recipe-name suggestions, immediate
collection planning, and repeated-query retry backoff without pausing game observation.
These controller tests simulate the game; full live rocket completion is not validated.
No bridge revision change or server restart is required for this Python-only update.

# Owned-server restart

189 Python/Lua/MCP tests, Python compilation and restart CLI help passed. Eight new tests
cover exact server-process identity (including viewer/wrong-executable rejection), active
controller exclusion, wrong-world refusal, failed-checkpoint refusal, explicit completed
save selection, named-save completion and rejection of stale completion logs. Process
termination and startup are mocked; actual Windows shutdown has not been exercised here.
No bridge revision change in this update. The restart command loads the already-shipped
revision 8 from disk after checkpointing the verified older server.

# Bridge revision 8: reach, interaction and recovery audit

181 Python/Lua/MCP tests and Python compilation passed. New cross-layer tests run the
Python controller against the actual Lua bridge in a Lua VM, with distance-limited
simulated walking/mining at the reported ore coordinates. This is not the Factorio engine.

Coverage added: unsafe corner rejection, path exhaustion outside interaction reach,
verified reach before mining, inventory-target mining completion, typed no-effect reach
rejection and its persistent receipt, bounded reapproach for mining/transfers without
duplicate insertion, uncertain-outcome recovery, restart across a persisted known
rejection, and consistent session correlation. Existing HTTP-to-planner-to-controller,
material shortage/recovery, layout, lifecycle, RCON and receipt tests remain included.

Actual reach, item yield and collision behavior must still pass the live engine. An
optional real-game canary is now `python tools/live_controller_smoke.py --gather iron-ore
--count 2` with the player stopped. It finds a charted target, runs approach/mining, checks
completion and records runtime/live-controller-smoke.json; it does change inventory through
normal mining. No live result is claimed here. The revised Lua bridge requires a saved
server restart; keeping the old server running cannot load revision 8.

# Smelting prerequisites and inspection-memory recovery

169 Python/Lua/MCP tests passed, plus Python compilation. New regressions reproduce a
three-ore/ten-plate mismatch and verify rejection before movement or fuel insertion,
existing furnace input/output/fuel reuse, restart recovery from an archived known partial
transfer, retained inspection facts across decisions/restarts, and execution-mode handoff
with a grounded recovery candidate. HTTP tests check that the recovery-only skill schema
does not leak into later ordinary requests. These are simulated engine/HTTP tests; the
user's live continuation is still the acceptance check.

The uploaded logs show real navigation and fuel insertion succeeded before a short ore
transfer, followed by repeated guide/technology reads and a budget pause. The update
addresses those mechanisms without resetting the world or changing bridge revision 7.

# Valid model-response dispatch regression

Fixed the `Controller.event()` parameter collision when a valid model decision included
its `kind` metadata. The event name is now positional-only and distinct from payload keys.
162 Python/Lua/MCP tests and Python compilation passed. New integration coverage uses
actual HTTP fixture responses through the planner worker and controller: inspect, persist
a note, execute navigation and verify completion in the simulated game. A separate test
checks event metadata directly. This closes a gap between earlier adapter and controller
tests; it is not a live Factorio acceptance result. No bridge update is needed.

# Player logging and decision-shape diagnostics

160 Python/Lua/MCP tests passed. Python compilation and `runner.py play --help` passed.
New tests cover response-field diagnostics, safe transport normalization, ambiguous and
multi-call rejection, diagnostic transcript exclusion, endpoint credential redaction,
readable/JSON files, rotation, retry feedback/backoff and resume budget reset. The HTTP
fixture reproduces invalid decision shape; the original response from the user's Qwen
server was not captured by the old logger, so its exact malformed field remains unknown.
No live user-endpoint or gameplay claim is made. This update does not change bridge 7.

# Standalone controller and bridge revision 7 validation

148 Python/Lua/MCP tests and 8 Node compatibility tests passed locally. TypeScript
checking, Python compilation and the standalone CLI help entry point passed. The model
adapter uses an actual local HTTP fixture server; this is not the user's Qwen endpoint.
Lua tests execute bridge code against mocks, not the Factorio engine.

New coverage includes asynchronous planning without blocking game ticks, bounded context,
persisted jobs/receipts, missing saved receipts, uncertain-mutation isolation, bounded path
recovery, measured gathering/crafting/production, exact transfers, startup controller
lease inheritance, external pause/resume, health response, live-graph prerequisite
selection, and construction checks. Layout cases cover rotated prototype ports, charting,
protected footprints, collisions, water/steam incompatibility, direction/offset failures,
missing water, disconnected poles and missing loads. Power completion rejects a working
generator when its load is unpowered or on a different network and requires sustained evidence.

Not executed here: live Windows/Steam binding, user's actual Qwen service, actual port
projection/physics in Factorio, all production stages, multiple seeds, or a full rocket
launch. These remain required acceptance gates. See [API audit](API_AUDIT.md),
[whole-game coverage](playbooks/whole-game.md) and [standalone instructions](STANDALONE_PLAYER.md).
Do not confuse a knowledge index, predicted layout, mocked regression or connection test
with a live end-to-end result. Historical results follow.

# Revision 6 validation

109 Python/Lua/MCP tests and 8 Node plugin tests passed; TypeScript type-check passed.
New cases cover bounded state-change feedback, compact evidence handoff, unflagged
entity lookup through old build receipts/inspection, invalid cached entities, and
independent order-recovery fingerprints. Tests use mocks, not the live Factorio engine.
No measured end-to-end speedup or real-time latency guarantee is claimed.

# Setup failure regression

103 Python/Lua/MCP tests passed after the setup fix, including seven new setup tests.
The actual Python MCP handshake listed all 34 tools. Configuration now succeeds without
Node/npm and survives npm-install failure; malformed config remains untouched. JSONC
settings/comments outside replaced values and other MCP servers are preserved. This
reproduces the reported failed-setup path in tests, not a live Windows/OpenCode session.

# Revision 5 validation

Local validation: 96 Python/Lua/MCP tests and 7 Node plugin tests passed.
TypeScript SDK type-check and Python compilation passed; 34 MCP tools registered.
No real Factorio engine or Steam viewer was available for live testing.

See [PLAYER_HARNESS.md](PLAYER_HARNESS.md) for the new regression coverage and live gates.
Earlier validation records below remain historical; no live rocket run is claimed.

# Validation and remaining acceptance gates

Implementation session: 2026-12-26.

## Executed in this development environment

- Python standard-library test suite: **77 tests passed**, no skips with Lua test dependency installed.
- Real Lua bridge parsed and executed in a Lua VM with mocked Factorio objects.
- RCON socket tests used actual local TCP sockets and fragmented/multipart byte streams.
- MCP stdio server started, initialized, and listed all eleven tools through the MCP client.
- Calling an observation tool without installation/configuration returned a tool error.
- Python modules compiled successfully.

These tests establish code behavior under the tested conditions. They do not establish
that the Factorio engine accepts every call, that Steam joins, or that an LLM can finish a rocket.

Revision 4 adds mocked trigger/science distinction, no-power diagnosis, partial/queued
craft handling, compact world-scoped briefing and advisory stall detection. These checks
do not establish OpenCode interruption behavior or a live-game speedup.

## Coverage

| Area | Checked |
|---|---|
| RCON | Fragmentation, UTF-8 split across packets, multipart completion, bad authentication, truncated/oversized frames, malformed bridge replies, Lua string escaping |
| Startup | Existing-world attachment, wrong-world rejection, patch-version mismatch, latest-save selection, no corrupt-save fallback, isolated mod/config paths, startup lock |
| Persistence | Idempotent configuration, secret outside config, world-scoped memory, required action IDs |
| Bridge | Duplicate/conflicting IDs, failed receipts, item consumption/refund, reach guard, module protection, one active character job, blocked/no-progress path, cancellation, bounded arguments |
| Evidence | New event accepted, old launch rejected, wrong identities/force rejected, rollback rejected, launch order rejected, runner-owned silo filtering |
| Planning | Recipe yield and machine speed arithmetic, rotations/bill of materials, nonfinite coordinates rejected, SVG label escaping |

## Not executed here

This environment has no Steam/Factorio binary. The official headless download returned
HTTP 403, so live engine validation could not be performed. No game binary was substituted,
no test was relabeled as live, and no rocket launch is claimed.

| Gate | Required evidence | Status |
|---|---|---|
| Steam cold start | Closed client -> isolated world -> bridge -> joined Steam viewer | Pending on user's machine |
| Live read suite | `python tools/live_smoke.py` writes successful runtime/live-smoke.json | Pending |
| Live job/receipt | `python tools/live_smoke.py --exercise` finishes bounded same-position walk and receipt replay | Pending |
| Production mechanics | Mine/craft/build/fuel/power/transfer/research each succeed and produce measured inventory/production changes | Pending |
| Restart | Finished save, stop server, resume same world/character/modules/receipts | Pending |
| Autonomous rocket | Actual finished launch from runner-built silo, measured with no human help | Pending |
| Long-running play | Further verified production/launch milestones across context compaction and reconnects | Pending |

Run the live read suite before prolonged play on a new version. The startup tool itself
also checks observation, scan, recipe, technology and evidence serializers before returning
ready. Never weaken a failing verifier or reset a failed world to call a gate passed.

## Limits relevant to reliability

- The plugin is a continuation mechanism, not proof that the model's plan will succeed.
- Forever mode intentionally does not run finite acceptance contracts. Use optional finite
  mode for a host-verified launch milestone.
- Protected module bounds are conservative. Replacement/decommissioning is not yet exposed.
- A full inferred fluid/power/material graph, automatic layout optimizer and advanced
  blueprint library are future extensions; current named module dependencies are declared.
- Real simulation movement/crafting of the scripted character needs engine validation.
- Autosave/checkpoint requests are not atomic transactions with local memory. Reconcile
  live state after a crash; recent progress can be lost since the last finished save.
- The guard layer shares OS permissions and RCON access with the agent. It is not an
  adversarial security boundary. Do not treat a modded automation run as Steam-achievement evidence.


## Crash-site regression

Run `python tools/headless_regression.py --binary PATH_TO_FACTORIO --fire`.
The disposable world uses seed 567108927. Only its temporary bridge copy
creates a crash-site flame near the original route and one under the miner.
The headless character charts the route by walking before requesting the
coal patch. Check for a full-health detour, actual HP loss, verified escape,
a different coal tile, exactly 12 coal and no rejected action or pause.
The test uses normal game speed and does not require Qwen or a Steam viewer.
