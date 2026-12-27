# Factory-first production

Use `play.cmd` with the existing world and controller state. This is a Python update for the standalone rocket goal. Bridge 16 stays unchanged. Stop any previous controller cleanly before pulling. A queued craft may finish first. Keep the save, runtime directory, and action receipts together.

## Why the controller changed

The overnight run on December 26–27 lasted 9 h 48 min. Matching the controller run to bridge action IDs accounted for all 4,088 actions. The combined bridge file also had a malformed row and activity from other sessions. Counts below are scoped to the overnight controller run.

| Observed work | Result |
| --- | --- |
| Completed skills | 1,435 of 1,441 starts, five research deferrals, one craft still open |
| Gather and smelt | 602 gathers and 433 smelts occupied about 6 h 34 min combined, including travel and waiting |
| Inventory crafts | 307 dispatches, 306 completed craft skills |
| Science gained during completed crafts | 420 red, 266 green |
| New construction | Zero builds and zero machine recipe assignments |
| Research | Eight more technologies in the live snapshots, including engine and fluid handling |

The old material planner repeatedly found a way to make the next ten packs with the character. Success on those skills did not tell us whether throughput was growing. The existing lab, boiler and furnaces predated this run.

## How the standalone player now works

The controller proposes one bounded action from live observations. Qwen still selects research and handles unsupported situations. Routine production uses the same guarded controller and receipt journal without a separate model call per transfer.

1. Survey charted resources. Reuse a starter drill and furnace when available. In an established world without a drill, use existing supplies and unprotected furnaces to make the first kit. A bounded survey around spawn looks for missing raw materials.
2. Aim for two iron lines, one copper line and a coal drill feeding a chest. Place the receiver first. The engine checks placement and a common work position. After construction the drill's actual drop target must match the intended receiver.
3. Use live recipe unlocks and an energized station. Place dedicated assembling machines for gears, cable and circuits first, then demanded red and green science components. Extend coverage with small poles where needed. Confirm the recipe, charge and network. Do not copy or rotate an installed cell to change recipes.
4. Use inventory crafting for startup, exact research triggers and construction parts that lack a dedicated producer. Once powered assembly is available, block direct and work-order handcrafts of red and green packs. Machine-made intermediates have priority. A controller-requested construction kit can use a missing intermediate until its machine exists.
5. Load batches of at most 20 cycles. The character can stock up, service fuel or prepare another ingredient while machines work. An in-flight batch can reduce planned demand but cannot fund a transfer. Check the actual output inventory before collection. Register a working cell on first extraction if its footprint is clear. A partial build keeps its member IDs for diagnosis.
6. Deliver packs to the lab. Research can start with both required inputs present, and a verified plant can continue researching while the next batch is prepared. An unchanged machine buffer and cycle progress across 60 seconds of continuous checks prompts diagnosis.

The first target is a working starter factory. The character still carries materials between workstations and services fuel. This does not implement a complete belt bus, oil refinery, full late-game automation, or a verified rocket launch.

## Measure the next run

Run `python tools/run_report.py` to summarize the latest run with skill starts. Pass a path and optional `--run ID` to inspect an archive. The command reads controller events only. It reports completed skill time separately from open work. `handcraft_gains` measures positive inventory deltas during craft skills. `collected_from_cells` counts confirmed extractions, excluding stock still inside machines. A missing event on older versions is not evidence that a machine never ran.

Watch for green **BUILT** followed by **PRODUCED** and actual deliveries. A loaded assembler alone proves no output. Inspect `factory_cells`, `factory_watch` and the latest blocked step if work stalls. Full unchanged recipe and technology catalogs are omitted from repeated controller log writes. Live reads still run, and individual action receipts remain logged.

## Validation and references

Run `python -m unittest discover -s tests -v` with the project test extras installed. The overnight regression simulates two rounds of red and green science demand with material accounting. Simulated time and placements do not establish live throughput.

For a disposable Factorio 2.1.28 Linux headless test run `python tools/headless_regression.py --binary /path/to/factorio --server --factory`. The benchmark uses isolated test equipment to check all four drill directions against both receivers, a powered gear assembler, character transfers, steam and outages. Separate RCON worlds check ordinary starter items, placement, plate collection, protection and restart. The playerless benchmark reports native lab trigger credit separately. It cannot validate Steam follower credit or the Qwen endpoint.

The design follows the [Factorio quick start guide](https://wiki.factorio.com/Tutorial:Quick_start_guide), [direct furnace feeding](https://wiki.factorio.com/Crafting), and [assembling machine capabilities](https://wiki.factorio.com/Assembling_machine_1). The small line counts are initial controller choices. Actual output and live recipe data govern supply.
