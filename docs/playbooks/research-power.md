# Research and power dependencies

Read the named technology first. The response gives research_mode, trigger, prerequisites,
missing_prerequisites and researched. Do not infer the mode from empty science ingredients.

## Trigger technology

Use the exact live trigger type, item/entity and count. `research` cannot enqueue a trigger
technology and now reports that explicitly. Check prerequisites before acting. If the
specified action completed but researched remains false, retain both observations as an
unresolved discrepancy. Do not claim the bridge or game is broken without a controlled test.
A crafted item in inventory does not by itself prove the game credited a technology trigger.
Never grant research or fabricate a completion event to hide this discrepancy.

## Science technology

Check prerequisites -> unlocked pack recipes -> powered lab -> required packs delivered
-> selected research -> research_progress over ticks. Lab no_power is actionable even when
another research issue remains unresolved. Inspect each actual dependency instead of
searching the web for why an unpowered lab has made no science progress.

## Establish basic steam power

Query the live recipes and unlocks for offshore-pump, pipes, boiler, steam-engine and poles.
Find charted water with scan tiles=true. If absent, explore reachable frontier segments;
absence in a charted scan does not mean there is no water on the map. Read placement and
inspect connections/directions. Plan a source-to-load chain: water -> boiler with compatible
fuel -> steam engine -> connected poles -> lab. Reserve access and expansion room.

Use placement before consuming machines, then verify fluid input/output, engine operation,
pole coverage and lab status. Do not assume touching machines are connected or that a pole
implies working generation. Supply the required science packs and observe research advance.
A no_power fix is not evidence that a separate craft-item trigger was satisfied.
