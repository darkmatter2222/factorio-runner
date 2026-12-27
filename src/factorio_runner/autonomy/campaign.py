"""Base-game rocket dependency audit and live late-game production service."""

import math
from collections import Counter

from .knowledge import technology_frontier
from .steam import contents, powered

SILO = "rocket-silo"
PART = "rocket-part"
PARTS = 100  # pinned 2.1.28 base prototype, Space Age disabled
RAW = {"iron-ore", "copper-ore", "coal", "stone", "water", "crude-oil"}
PROCESS = {
    "oil-processing": "oil-refinery",
    "chemistry": "chemical-plant",
    "crafting-with-fluid": "assembling-machine-2",
    "rocket-building": SILO,
    "advanced-crafting": "assembling-machine-1",
    "crafting": "assembling-machine-1",
    "smelting": "stone-furnace",
}


def routes(recipes):
    # Barrel emptying and recycling are transport/recovery, not raw supply.
    options = {}
    for r in recipes:
        if "recycling" in r.get("categories", []) or r["name"].startswith("empty-"):
            continue
        for product in r.get("products", []):
            name = product["name"]
            priority = (
                r.get("enabled", False),
                r["name"] == name,
                r["name"] in ("advanced-oil-processing", "solid-fuel-from-light-oil"),
                r["name"] in ("basic-oil-processing", "solid-fuel-from-petroleum-gas"),
            )
            if name not in options or priority > options[name][0]:
                options[name] = (priority, r, product)
    return {k: v[1:] for k, v in options.items()}


def audit(techs, recipes, obs):
    frontier = technology_frontier(techs)
    index = {t["name"]: t for t in techs}
    seen = set()
    packs = Counter()
    triggers = {}

    def visit(name):
        t = index.get(name)
        if name in seen or not t or t.get("researched"):
            return
        seen.add(name)
        for parent in t.get("prerequisites", []):
            visit(parent)
        if t.get("trigger"):
            triggers[name] = t["trigger"]
        else:
            for pack in t.get("ingredients", []):
                packs[pack["name"]] += pack["amount"] * t["count"]

    visit(SILO)
    by = routes(recipes)
    steps = Counter()
    resources = Counter()
    surplus = Counter()
    gaps = set()
    locked = set()
    machines = {}

    def demand(item, n, path):
        if item in RAW:
            resources[item] += n
            return
        if item in path or item not in by:
            gaps.add(item)
            return
        r, p = by[item]
        if not p.get("amount") or p.get("probability", 1) != 1:
            gaps.add(item)
            return
        if not r.get("enabled"):
            locked.add(r["name"])
        count = max(0, math.ceil((n - surplus[item]) / p["amount"]))
        if count:
            steps[r["name"]] += count
            machines[r["name"]] = next(
                (PROCESS[k] for k in r["categories"] if k in PROCESS), "check prototype"
            )
            for out in r["products"]:
                surplus[out["name"]] += count * out.get("amount", 0)
            for i in r["ingredients"]:
                demand(i["name"], i["amount"] * count, path | {item})
        surplus[item] -= n

    for item, n in sorted(packs.items()):
        demand(item, n, set())
    demand(SILO, 1, set())
    demand(PART, PARTS, set())
    return dict(
        tick=obs["tick"],
        verified_launches=obs.get("launch_count", 0),
        remaining_technologies=len(seen),
        ready=[t["name"] for t in frontier["ready"]],
        missing_definitions=frontier["missing_definitions"],
        triggers=triggers,
        science=packs,
        recipe_cycles=steps,
        facilities=machines,
        locked=sorted(locked),
        raw_inputs=resources,
        unresolved=sorted(gaps),
        basis="Gross from zero for remaining full technologies, one silo and 100 parts. Excludes infrastructure, existing buffers, productivity, partial research and fuel. Oil uses one route with shared outputs, no cracking optimization.",
    )


def handoff(product, recipe, reason, **fields):
    return dict(
        mode="production engineering",
        target=product,
        reason=reason,
        recipe=recipe["name"],
        facility=next((PROCESS[x] for x in recipe["categories"] if x in PROCESS), None),
        inputs=recipe["ingredients"],
        **fields,
    )


def operate(factory, recipe, product, cycles):
    """Only service a runner-built producer after exact identity/recipe checks."""
    from .factory import step, task, transfer

    c = factory.c
    registry = c.state.get("production_units", {})
    kind = next((PROCESS[x] for x in recipe["categories"] if x in PROCESS), None)
    unit = registry.get(recipe["name"])
    if not unit:
        for ing in recipe["ingredients"]:
            if ing.get("type") != "fluid":
                continue
            name = ing["name"]
            if name in ("water", "crude-oil"):
                continue
            route = routes(factory.recipes).get(name)
            if not route or not route[0].get("enabled"):
                return handoff(product, recipe, "Unlock the upstream fluid route", missing_fluid=name)
            upstream = route[0]
            if upstream["name"] not in registry and upstream["name"] != recipe["name"]:
                return operate(factory, upstream, name, 1)
        if kind and not factory.stock[kind] and kind in factory.enabled and kind != product:
            kit = factory.make(kind, 1)
            if kit:
                return kit
        return handoff(
            product,
            recipe,
            "Project a powered facility with compatible fluid ports. Build and set the exact recipe, then verify output.",
        )
    e = c.client.request("entity", {"unit_number": unit})
    if (
        e.get("force") != "player"
        or e.get("unit_number") != unit
        or e.get("name") != kind
        or e.get("recipe") != recipe["name"]
    ):
        return handoff(product, recipe, "Reconcile changed production unit", unit=unit)
    if kind == SILO and e.get("status_name") == "waiting_to_launch_rocket":
        return task("launch rocket", step("launch", unit_number=unit))
    out = contents(e, "crafter_output")
    if out and out[product] and recipe["products"][0].get("type", "item") == "item":
        return task(product, transfer(e, "crafter_output", product, out[product], True))
    if not powered(e):
        return handoff(product, recipe, "Restore power to the existing facility", unit=unit)
    fluids = Counter()
    for box in e.get("fluids", []):
        fluid = box.get("fluid")
        if fluid:
            fluids[fluid["name"]] += fluid["amount"]
    source = contents(e, "crafter_input")
    for i in recipe["ingredients"]:
        key = i["name"]
        if i.get("type") == "fluid":
            if fluids[key] < i["amount"] and e.get("status_name") != "working":
                return handoff(
                    product,
                    recipe,
                    "Route missing fluid to existing producer",
                    unit=unit,
                    missing_fluid=key,
                    fluids=fluids,
                )
        elif source is not None:
            missing = i["amount"] * min(5, cycles) - source[key]
            if missing > 0:
                if factory.stock[key]:
                    return task(
                        product, transfer(e, "crafter_input", key, min(missing, factory.stock[key]))
                    )
                action = factory.make(key, missing)
                if action:
                    return action
    return handoff(
        product,
        recipe,
        "Inspect progress, input buffers and outlet on the existing producer. Do not duplicate it.",
        unit=unit,
        status=e.get("status_name"),
    )


def endgame(factory):
    from .factory import part as entity
    from .factory import step, task

    silo = factory.enabled.get(SILO)
    part = factory.enabled.get(PART)
    if not silo or not part:
        return {"reason": "Check silo and rocket part recipe availability"}
    if PART not in factory.c.state.get("production_units", {}):
        if factory.stock[SILO]:
            if factory.poles:
                sites = (
                    [entity(SILO, pole["position"]["x"] + dx, pole["position"]["y"] + dy)]
                    for pole in factory.poles
                    for dx, dy in ((6, 0), (-6, 0), (0, 6), (0, -6), (6, 6), (-6, 6), (6, -6), (-6, -6))
                )
                return factory.build(SILO, sites)
            return handoff(
                PART, part, "Place the silo on a projected powered site. Its rocket part recipe is fixed."
            )
        # Reserve each construction input before asking for the single silo.
        for ing in silo["ingredients"]:
            if factory.stock[ing["name"]] < ing["amount"]:
                action = factory.make(ing["name"], min(ing["amount"], factory.stock[ing["name"]] + 20))
                if action:
                    return action
                return handoff(
                    SILO, silo, "Complete missing silo construction input", missing=ing["name"]
                )
        return task(SILO, step("craft", recipe=SILO, count=1), bootstrap=SILO)
    return operate(factory, part, PART, 5)


class OutputMeter:
    """Measure actual force production in game time. No credit for transfers."""

    def __init__(self):
        self.sample = None
        self.quiet = 0

    def update(self, obs):
        tick = obs["tick"]
        counts = Counter(obs.get("production") or {})
        if self.sample is None or tick < self.sample[0]:
            self.sample = (tick, counts)
            self.quiet = 0
            return
        elapsed = tick - self.sample[0]
        if elapsed < 3600:
            return
        produced = counts - self.sample[1]
        self.sample = tick, counts
        flow = {
            k: round(n * 3600 / elapsed, 2)
            for k, n in produced.items()
            if k
            in (
                "iron-plate",
                "copper-plate",
                "steel-plate",
                "plastic-bar",
                "advanced-circuit",
                "processing-unit",
                "rocket-part",
                "low-density-structure",
                "rocket-fuel",
            )
            or k.endswith("-science-pack")
        }
        self.quiet = 0 if flow else self.quiet + elapsed
        return dict(
            per_minute=flow,
            quiet_seconds=self.quiet // 60,
            window_ticks=elapsed,
            research=obs.get("research"),
            launch_count=obs.get("launch_count", 0),
        )
