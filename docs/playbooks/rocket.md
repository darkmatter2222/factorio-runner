# Rocket objective and repeatable launches

Inspect technology_frontier with target rocket-silo. Follow actual prerequisite definitions
and trigger requirements. Query the silo and rocket-part recipes from the running game;
do not reuse remembered rocket-control-unit costs or assume base-game and Space Age rules
are identical. Query every desired advanced product by its product name.

Establish sustainable production for the observed required sciences and intermediates.
Verify processing machines, fluid inputs, power and output delivery separately. Plan the
silo site with reachable insertion positions and sufficient supply corridors. Reserve the
construction materials separately from rocket-part ingredients. Once placed, preserve the
silo and partially built rocket; mining it is not a harmless way to adjust the layout.

Supply the actual silo inventories, observe readiness, and provide whatever payload the
running rules require. The launch call can reject a not-ready silo. A successful call is
only a launch request. Wait for persisted bridge launch-event evidence, then record the
world identity, tick, silo identity and observed count. Never report a rocket from a model
statement, a completed research, or a construction receipt.

After the first verified launch, find the limiting replenishment stream and make repeated
launches sustainable. Compare measured rocket intervals and input deficits, without changing
speed or granting items. Save periodically and reconcile world tick and receipts after restart.

Acceptance requires an unbroken live trace from supported fresh world to a real launch.
This has not been demonstrated by unit tests, mocked APIs, or the connection canary.
Reference: https://wiki.factorio.com/Rocket_silo .
