# Factorio operating index

Read this index once per fresh context; load only the playbook needed now. Live recipes,
technology prototypes and observed state override generic advice. This is a navigation
index, not a full copy of the wiki or proof that a recipe is available.

| Current situation | Read | First evidence | Useful next work |
|---|---|---|---|
| Resuming, repeated investigation, unclear objective | [Control loop](playbooks/control-loop.md) | game_brief / `python runner.py brief` | One measured work order |
| Ore, fuel, furnaces, early inventory shortages | [Production](playbooks/production.md) | resources, inventory, machine status | Establish a small sustainable material buffer |
| Lab idle, missing power, locked technology | [Research and power](playbooks/research-power.md) | technology.trigger, missing_prerequisites, lab status | Resolve the actual dependency |
| Movement, placement, transfers fail | [Recovery](playbooks/recovery.md) | failure receipt + targeted inspect | One bounded correction |
| Oil, intermediate products, silo supply | [Production](playbooks/production.md) | live recipes, prerequisite tree, measured inputs | One tested production cell at a time |

## Standalone knowledge retrieval

`inspect playbook {"name":"whole_game"}` loads the complete objective/coverage map.
Other names: index, production, research_power, logistics, oil, rocket, recovery.
`inspect technology_frontier {"target":"rocket-silo"}` computes the unfinished live
prerequisite graph, distinguishes triggers from science, and reports missing definitions.
Load one relevant subject at a time; do not stuff the whole wiki into each model request.

Read [whole-game coverage](playbooks/whole-game.md), [logistics](playbooks/logistics.md),
[oil/fluids](playbooks/oil.md), and [rocket acceptance](playbooks/rocket.md). Coverage is
not a claim that every indexed system has an executable controller or live validation.

## Contracts that avoid rediscovering tool mechanics

- `inspect` reads charted entities at range; transfer/mining require reach.
- Walk toward a free adjacent position, not a furnace's occupied center. Segments <=128 tiles.
- `placement` is a dry run and returns the normalized position; no need to read its source.
- `step` waits up to 40 seconds, then returns live evidence. A still-running job/queue must
  be reconciled, not submitted again under another ID. Craft can queue only part of a batch.
- Use `--args-file` and `remember --value-file` on Windows to avoid JSON quoting churn.
- Drill outputs go to drop_position/receiver. Ground stacks require pickup.
- Science research needs a powered, supplied lab; a craft-item trigger is a different
  condition. Do not infer that fixing lab power fixes a failed craft-item trigger.
- Machine diagnostics cover up to 128 recent runner-owned entities; truncated/unknown
  telemetry is not evidence that the rest of the factory is healthy.

## Knowledge quality

Each reusable lesson needs game version, observation/receipt tick, scope, and a status:
verified, hypothesis, or contradicted. Keep a compact fact once, not repeated summaries.
Never promote a wiki guess or one failed action into a global game rule. Lookup order:
live API -> relevant playbook -> one version-matched official search -> one controlled test.
For API mechanics use https://lua-api.factorio.com/2.1.28/index-runtime.html; for recipe
and trigger definitions query the running bridge first, then the matching wube/factorio-data tag.
