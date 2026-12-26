# Productive control loop

OpenCode supplies reasoning and tools. MasterGoal supplies continuation. The Factorio
bridge supplies authoritative observations and guarded actions. None alone is an expert
factory planner. Use a short decision cycle instead of a long coding investigation.

1. Read game_brief (CLI brief). Reconcile the active job/queue and pending receipt.
2. Keep one `work-order` memory: objective, prerequisite, target entity/area, next action,
   original action ID/args, expected measurable result, retry count, fallback, and last evidence.
3. Choose the smallest action that advances that objective; use step. Compare actual result.
4. On success update just the changed facts. At a milestone save and select the next work order.
5. On failure check the recovery playbook. After two different targeted diagnostic checks
   without new evidence, defer the issue and choose an independent known prerequisite.
   If nothing useful is available, report a concrete blocker. Do not invent activity.

## Investigation budget (agent policy, not an enforced timer)

Normally act within four reads. Do not read Python/Lua source to rediscover documented
arguments. Use no more than one initial web search and one follow-up for a specific
unknown. Search version-matched official documentation/data, not broad forum speculation.
Record the claim, source, decisive test and what would disprove it in `deferred-issues`.
A new wording of the same theory is not new evidence. On compaction retain the budget
and disproven hypotheses; do not start an exhausted investigation from zero.

If a lab is unpowered while a craft trigger is unexplained, preserve the trigger issue
and build the already-unlocked power prerequisites. Do not spend another lab's ingredients
on an identical speculative test. Start useful smelting before a bounded lookup where safe.
Do not issue conflicting character jobs or launch another controller.

## What counts as progress

A needed item buffer, working material transfer, powered production, research completion,
or verified launch is progress. An intentional bounded wait for production is valid.
Walking in circles, stockpiling unrelated items, repeated reads and more prose are not.
The advisory stall detector ignores ticks/background production, but movement can still
reset its activity fingerprint; it is not a milestone verifier or a forced interruption.

## Compact memory

Keep work-order, current-task and deferred-issues small (each <=4,000 serialized characters
for brief). Do not paste full chat logs, whole tech trees, all historic action IDs, source
snippets or repeated inventories into the next context. Receipts already retain action IDs.
After a restart verify live state; memory is intent, not proof.
