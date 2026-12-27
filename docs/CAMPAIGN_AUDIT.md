# Campaign audit | Base game 2.1.28

## Verdict

The largest risk is throughput. A controller can finish thousands of actions and still be many days from launch. Measure the limiting product and elapsed time to each verified technology. A full autonomous launch on a fresh seed remains unverified.

Run `python runner.py audit` while the server is up. This read-only report walks the actual rocket-silo technology graph, deduplicates shared dependencies, totals pack demand, expands recipes including fluids, and includes silo construction plus 100 rocket parts. The base prototype installed for this test uses 100 parts. Space Age is disabled. Check `missing_definitions` and `unresolved` before using the numbers. Qwen can inspect `campaign` with empty arguments.

## Demand at the last overnight snapshot

The uploaded controller run lasted 9 h 48 min with 4,088 actions, zero builds and zero recipe assignments. The final complete bridge catalogs contained 217 recipes. At that point 32 required technologies remained. The calculation reached raw inputs through 36 recipes with zero unresolved ingredients.

| Science | Gross packs |
| --- | ---: |
| Automation | 5,520 |
| Logistic | 5,520 |
| Chemical | 3,350 |
| Production | 1,600 |
| Utility | 1,000 |

| Input | Gross units | Average per minute for an illustrative 8-hour budget |
| --- | ---: | ---: |
| Iron ore | 245,425 | 511.3 |
| Copper ore | 188,163 | 392.0 |
| Coal | 19,106 | 39.8 |
| Stone | 19,690 | 41.0 |
| Crude oil | 802,400 | 1,671.7 |
| Water | 515,790 | 1,074.6 |

This is a planning estimate for the saved state. It uses full outstanding research costs and assumes no inventory, productivity or partial research credit. It excludes building the rest of the factory, fuel and output disposal. It uses one oil route and credits coproducts without optimizing cracking. The rates are arithmetic targets, not observed performance. For context two unmodified burner drills at 0.25 ore per second each give just 30 iron ore per minute at perfect uptime. That is a factor of 17 below even this average. The two starter iron lines are insufficient for a fast run.

## Priorities and acceptance checks

| Priority | Area | Current implementation | Remaining opportunity and acceptance test |
| --- | --- | --- | --- |
| P0 | Sustained mining and logistics | Direct drill feeds, protected cells, character transport, plate and ingredient rates | Build scalable electric mining, smelter banks, paired belt lanes and inserters. Demonstrate rising plates per minute with the character absent for ten minutes. |
| P0 | Power and fuel | Steam projection, load checks and boiler recovery | Add demand-based generation expansion and automatic fuel delivery. Keep the grid powered during simultaneous smelting, research and assembly. |
| P0 | Oil and chemistry | Charted well survey, pumpjack kit, upstream fluid requirements, service of configured machines | Qwen must still project and connect wells, refinery, water, chemical plants and fluid inputs. Validate fluid identity, flow, tank levels and cracking under blocked outputs on several seeds. |
| P0 | Science and manufacturing | Basic and advanced solid assemblers, steel and brick furnaces, all five pack dependencies, lab handoff | Scale beyond a dedicated producer per recipe and a single recorded lab. Verify measured consumption of every pack tier with no manual science. |
| P0 | First rocket | Silo kit, powered site proposals, ingredient supply, readiness gate and same-silo event check | Validate silo buffers, readiness status, launch and repeated replenishment against a real late save. Only a new event for the intended silo proves completion. |
| P1 | Travel and recovery | Bounded survey, collision checks, retries, persisted IDs, no duplicate placement on partial build | Add connected walking corridors, safe repair of interrupted layouts and replacement on depleted deposits. Exercise a blocked shore, isolated oil and an ore patch running dry. |
| P1 | Decisions and observability | Qwen handles open-ended engineering. Controller executes bounded work. Fresh logs and game-minute rate samples | Trigger a site-specific repair plan after sustained low throughput. Compare seeds on time to automation, blue science, silo and launch. |
| P1 | Startup and saves | Controller lock, verified checkpoint before switching a running server, isolated archives, restart tests | Exercise Windows Steam spectator reconnection and real player trigger credit. Test an interrupted archive on NTFS. |

## Run boundaries

Use `play.cmd --new-world` once for a fresh seed. Stop the current controller and close the follower first. The flag also works with `python runner.py start --watch --new-world`. It cannot be combined with `play --attach` or `play --check`. Subsequent `play.cmd` runs resume the current world. Ordinary Steam saves are outside this workflow.

Each standalone play or start archives previous player logs, rotated copies, error diagnostics and event journals under `runtime/runs/`. A running server keeps writing its own file until process restart. The server log is archived when launching a new process. Normal resumes retain controller state and receipts. A world switch preserves the prior runner configuration, server saves and controller state in `runtime/worlds/`. These directories are local and have no automatic retention limit. If a switch is interrupted, inspect the marker and archive before recovery. Never mix controller state and saves from different worlds.

Use `python tools/run_report.py` to measure actions and collected output. The controller emits `factory_rates` in game minutes from force production counters. These include handcrafts. Inventory transfers alone cannot increase them. A quiet interval is diagnostic and may include legitimate research, travel or construction.

## Validation boundary

The disposable Linux headless test exercises startup, mining, placement, direct furnace feed, extraction, module protection, checkpoint/restart, live campaign traversal, a new seed and a second restart. Run it with `python tools/headless_regression.py --binary /path/to/factorio --factory`. Unit tests cover late production decisions and launch evidence. No measured speedup, live Qwen run, Windows UI test or complete rocket run is claimed.

References include the [base rocket part requirements](https://wiki.factorio.com/Rocket_part), [burner drill throughput](https://wiki.factorio.com/Burner_mining_drill), and [engine status definitions](https://lua-api.factorio.com/latest/defines.html).
