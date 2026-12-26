# Progress Log — Autonomous Factorio Play

Durable record of measured in-world progress. Live Factorio state is authoritative;
this log is a checkpoint snapshot, not authority. Full operation/receipt audit trail:
`runtime/events.jsonl`.

## Session — steam-power milestone (2026-12-26, ticks ~240k–311k)

World `7762d009-8bc8-46d6-9b90-5fff76286ff7`, seed 222222, Factorio 2.1.28 (build
88205), bridge rev 3, peaceful base game. Viewer `darkmatter2222` follows the AI.

### Built / researched

- Lab 19 at (−60.5, −3.5) (unit 19, `no_power`).
- Researched: `electronics`, `steam-power`.
- Furnace 17 (copper, (−81, 23)), furnace 18 (iron, (−64, −2)) idle.
- No modules registered yet; `modules` empty.

### Gathered (measured)

- Coal 2 → 32 (two 1800-tick mine jobs on node (−16.5, 28.5), ~15/job).
- Iron ore 0 → 73 (mine jobs on node (−62.5, −4.5)=204, ~15/job; first job after a
  walk yielded 0 — see lessons learned).
- Wood 4 appeared in inventory (source unobserved; usable for poles).
- Inventory at stop (tick ~311417): coal 32, stone 10, iron-ore 73, iron-plate 12,
  iron-gear-wheel 2, copper-cable 4, copper-ore 5, wood 4. Character at
  (−62.8, −4.1), iron field.

### Resource survey (radius 120 from coast)

- iron-ore: 927 tiles / 478 496 amt, bounds [−79.5, −38.5]–[−42.5, −3.5]; field
  nodes (−62.5, −4.5)≈145 left, (−61.5, −4.5)=216, (−63.5, −4.5)=112.
- coal: 197 tiles, bounds [−26.5, 25.5]–[−11.5, 46.5].
- copper-ore: bounds [−79.5, 29.5]–[−73.5, 42.5]. stone: bounds
  [−50.5, 87.5]–[−32.5, 102.5].
- Water: east coast, shore x≈41, water x≥42 (y −30..9+); ~105 tiles to base.

### Committed power plan (memory key `power-plan`)

Steam-pipe run (chosen over a pole run — only `small-electric-pole` is unlocked;
big/medium poles need steel):

1. Offshore pump at **(41.5, −5.5)** — placement handler confirmed `can_place=true`
   there; water tiles (x≥42) reject the pump.
2. Boiler beside the pump (4 pipe + 1 stone-furnace).
3. ~100 pipes west along y≈−6 to the base end.
4. Steam engine at (−60.5, −3.5) area near lab 19 (10 plate + 8 gear + 5 pipe).
5. 1–2 small-electric-pole (wood 1 + cable 2 → 2) between engine and lab.

Material math: ~143 iron plates total (117 pipe + 10 engine + 12 for 6 gears);
hold 12 plates + 73 ore → need ~54 more ore (~4 mine jobs). Coal 32 ✓ (~12 for
smelting + boiler fuel). Stone 10 ✓ (furnace needs 5).

### Blocker / open question

- `automation-science-pack` reads `researched=false` even though `electronics` and
  `steam-power` were both researched **before** the lab craft at tick 240869. The
  peer steer: ordering was not the cause; re-test empirically with fresh action IDs
  once lab materials exist (craft a 2nd lab). If it still fails, treat as evidence
  of an external blocker (bridge/game version) and report precisely.
- Lab 19 has no power until the steam run is built.

### Next actions (resume order)

1. ~4 more 1800-tick mine jobs (fresh IDs `mine-iron-power-007`+; 006 was
   dispatched and completed; 007+ were never issued) → then node (−61.5, −4.5).
2. Smelt at furnace 18 via `transfer` in small batches; poll until plates produced.
3. Craft ~117 pipe, 6 iron-gear-wheel, 1 stone-furnace.
4. Walk to the coast; build pump + boiler + pipe run (one `build` per call, unique
   ID each; `placement` first to check).
5. Steam engine at base end; chop 1–2 wood, craft poles, connect engine → lab;
   verify lab 19 flips from `no_power`.
6. Re-test the `automation-science-pack` trigger with a fresh-ID lab craft; check
   `technology` read.

### Stop conditions honored

Goal loop stopped at tick ~311417: in-flight job `mine-iron-power-06` had already
finished (`time_budget`); `cancel-shutdown-001` confirmed no running job;
`checkpoint-stop-001` requested an async server save; final state remembered under
`power-plan`.
