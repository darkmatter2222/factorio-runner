# Factorio Runner operating contract

The user's normal entry point is `/goal forever goal.md` in this repository.
Use the factorio agent and load its skill; the skill contains the gameplay API/procedure.
The game index and source are references for the explicitly selected repair agent.
During gameplay load the relevant playbook instead of rereading implementation source.
Use brief and a single compact work-order; preserve deferred hypotheses and retry budgets
through compaction. Investigation is bounded; known independent prerequisites take priority.
One-time dependency/plugin setup is documented in README.md. Do not create another scheduler.

## Authority and scope

- Live Factorio state is authoritative. Memory and task notes are intentions.
- MasterGoal owns continuation; forever mode never declares a finite success.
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
