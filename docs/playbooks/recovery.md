# Bounded recovery

| Evidence | First correction | Stop repeating when |
|---|---|---|
| no_path to occupied entity center | Target a free adjacent tile within reach; shorten route | Two different routes fail: inspect obstacles |
| placement false | Use normalized spec; inspect nearby terrain/footprints | Two alternatives fail: choose another site |
| no_power / low_power | Trace generation, fuel/fluids, pole connection and coverage | Dependency identified: build/fix it |
| no_fuel / no_ingredients | Inspect named inventory and supply needed item | Supply unavailable: make that the work order |
| full_output | Route/extract output with guarded transfer | Receiver full: resolve downstream storage |
| craft partial / pending | Wait/check actual inventory; recalculate remaining crafts | Same shortage repeats: produce the missing input |
| Trigger technology rejected by research | Read technology.trigger and missing_prerequisites | Do not retry queueing a trigger |
| Timed-out action | action_status with original ID, observe, reconcile job | Never blindly issue a new action ID |
| Optional inspection warning after committed build | Inspect the returned entity; keep build receipt | Never rebuild because metadata was incomplete |
| Repeated Windows JSON errors | --args-file / --value-file | Stop changing shell quoting |
| Contract says action succeeded but expected effect absent | One live recheck, one discriminating test | Defer discrepancy; progress on independent prerequisite |

Failures retain their evidence and retry budget through compaction. A restart is not a
new world, a new action ID is not a recovery strategy, and a successful command is not
proof that the intended game effect occurred.
