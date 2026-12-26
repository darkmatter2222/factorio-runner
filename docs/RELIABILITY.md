# Revision 2: startup, follower and gameplay reliability

Preserves the world from commit 2fa694c. Stop the old goal and server, pull, then restart
OpenCode and `/goal forever goal.md`. The goal runs start then watch. Do not delete runtime
or runner.local.json. A running older bridge is rejected with a restart instruction.

## Changes tied to the observed failures

- 2.1 fluid inspection uses fluids_count/get_fluid; technology reads prototype.effects.
- Builds/rotations/recipe changes return committed=true even if optional inspection fails.
  Warnings identify incomplete telemetry. Stable receipts prevent duplicate actions.
- Ground pickup respects actual pickup distance and inventory capacity, preserves remainder.
- Charted resource aggregation replaces repeated tiny scans; recipe substring/product
  filters avoid false conclusions from guessed exact names. Transfers accept inventory names.
- Grid preflight and creation use the same oriented position and string force identifier.
- Spectator-follow begins on viewer join and renews after expiry. Unfollow stays spectator.
  Watch waits for the joined follower; already-connected viewers are reused.
- Crash-released OS startup locks replace stale PID-file locking. Legacy locks migrate
  only for a demonstrably dead owner. Semantic readiness errors fail promptly.
- JSONL appends are serialized. Action-and-wait returns receipt, job and observation in one
  call; timeout never submits a second action or cancels a still-running job.

## Evidence and remaining checks

All 64 Python/Lua tests passed locally; Python compilation and MCP startup/tool listing
also passed. Python unittest and Lua VM mocks exercise these cases. They are not Factorio engine tests.
Run `python tools/live_smoke.py --require-viewer` after startup for real read/inspection
and follower-state checks. This does not prove the video rendered: verify on stream that
walking changes position and the camera follows. Test a natural mine/craft/build/fuel/
transfer cycle, then a save/restart retaining the same world and AI character.
`--exercise` tests a same-position path/receipt only, not actual displacement.
No end-to-end rocket or Steam cold-start result is claimed from the development machine.

## Token and time discipline

The repeated goal now names one next milestone, limits routine discovery to four reads,
and uses step for bounded jobs. The skill holds argument details and is read once per
fresh context. Keep memory concise; logs are diagnostic artifacts, not repeated prompts.
Do not paste the entire run log into each continuation. Restart an active goal to reload
the edited prompt. A model's reasoning UI setting and backend template are separate.
The reviewed HomeAILab launcher has no Jinja template override; the checked-in Qwen4
3090 256K backend already has --jinja --reasoning off. The deployed backend is unverified.
Changing shared templates without testing tool-call parsing can break the harness, so
this update leaves them intact. Compare measured game milestones per minute after the
bug fixes rather than token throughput alone.
