# Factorio Runner operating contract

The preferred entry point is `python runner.py play` / `play.cmd`: a standalone Qwen
planner with a persistent game controller. Read docs/STANDALONE_PLAYER.md. OpenCode and
MasterGoal remain optional legacy clients; never run their goal loop beside standalone
play. The standalone runtime owns execution and continuation when selected. The user's
request to add this launcher supersedes the previous MasterGoal-only architecture.

## Authority and scope

- Live Factorio state is authoritative. Memory and task notes are intentions.
- Exactly one selected runtime owns continuation. Standalone play keeps improving after a launch; legacy MasterGoal forever remains available when standalone is stopped.
- The game bridge owns inventory, reach/collision checks, jobs, receipts and evidence.
- Start/attach is authorized for this repo's isolated local world and Steam viewer.
- Do not reset saves, grant items beyond bootstrap, unlock research, teleport, or change speed.
- Do not edit bridge, verifiers, config identity or game rules while playing to bypass a failure.
- Never touch the user's ordinary Steam saves or another running Factorio process.

## Operation

Start once with ensure_world_running. If already watching, attach to the existing world.
Observe, read memory, reconcile an outstanding job/action, then choose the next bounded task.
Every mutation needs a stable unique action_id recorded before issuing it. Preserve exact args
and ID across transport retries. Receipts survive saves; autosave gaps can still lose recent
world changes. Reconcile after restart; do not infer a transaction committed from an old log.
Register working sections as modules with member references, purpose, bounds and dependencies.
The bridge protects registered module members from mining/rotation/recipe changes. Place new
entities outside protected footprints. Deliberate module replacement/removal is not implemented.
Do not disable these guards; build additional capacity alongside existing sections.

## Development

Python 3.11+, standard-library core; MCP is optional dependency. Run:
`python -m unittest discover -s tests -v`.
Install test extras to include Lua VM tests: `python -m pip install -e ".[test,mcp]"`.
A mocked Lua runtime is not Factorio. Report separate results for unit tests, live bridge
smoke tests, Steam UI binding, restart canaries, and a true end-to-end rocket run.
Use tools/live_smoke.py on a live world, then tools/live_smoke.py --exercise for a small
no-displacement movement/receipt canary. Never claim a rocket run was completed by these canaries.
