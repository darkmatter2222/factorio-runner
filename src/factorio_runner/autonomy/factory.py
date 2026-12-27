"""Factory-first prerequisites for the stock Nauvis production chain.

Only propose ordinary controller skills. A placement receipt identifies a machine.
Output must be observed at that exact machine before it counts as supply.
"""

from collections import Counter

from ..factory_plan import inventory_counts, material_plan
from .campaign import SILO, operate
from .layout import VECTORS, validate_layout
from .steam import contents, live_part, powered

DRILL = "burner-mining-drill"
FURNACE = "stone-furnace"
CHEST = "iron-chest"
POLE = "small-electric-pole"
ASSEMBLER = "assembling-machine-1"
IRON, COPPER = "iron-plate", "copper-plate"
RED, GREEN = "automation-science-pack", "logistic-science-pack"
PRODUCTS = (
    "iron-gear-wheel",
    "copper-cable",
    "electronic-circuit",
    RED,
    "transport-belt",
    "inserter",
    GREEN,
)
AUTOMATED = PRODUCTS + (
    "advanced-circuit",
    "engine-unit",
    "pipe",
    "chemical-science-pack",
    "rail",
    "iron-stick",
    "electric-furnace",
    "productivity-module",
    "production-science-pack",
    "utility-science-pack",
    "flying-robot-frame",
    "low-density-structure",
)
SECONDARY = {"steel-plate": "iron-plate", "stone-brick": "stone"}
LINES = {"iron": IRON, "fuel": "coal", "copper": COPPER, "iron-2": IRON}


def part(item, x, y, direction=0):
    return dict(item=item, position=dict(x=x, y=y), direction=direction)


def mine_layouts(tiles, coal):
    """A two-tile drill drops on the left half of its forward edge when north."""
    seen = set()
    for tile in sorted(tiles, key=lambda t: -t["amount"]):
        pos = tile["position"]
        for sx, sy in ((0.5, 0.5), (-0.5, 0.5), (0.5, -0.5), (-0.5, -0.5)):
            x, y = pos["x"] + sx, pos["y"] + sy
            if (x, y) in seen:
                continue
            seen.add((x, y))
            for direction, (dx, dy) in VECTORS.items():
                if coal:
                    receiver = part(CHEST, x + 1.5 * dx + 0.5 * dy, y + 1.5 * dy - 0.5 * dx)
                else:
                    receiver = part(FURNACE, x + 2 * dx, y + 2 * dy)
                yield [receiver, part(DRILL, x, y, direction)]


def assembly_layouts(poles):
    # Square supply area. Keep the machine center within two tiles on one
    # axis and within three on the other. Leave an aisle between rows.
    for extend in (False, True):
        for pole in poles:
            x, y = pole["position"]["x"], pole["position"]["y"]
            for dx, dy in VECTORS.values():
                px, py = x + 6 * dx * extend, y + 6 * dy * extend
                extra = [part(POLE, px, py)] if extend else []
                for offset in (0, 2, -2, 1, -1):
                    yield extra + [part(ASSEMBLER, px + 3 * dx + dy * offset, py + 3 * dy - dx * offset)]


def projected(c, layouts):
    batch = []
    for entry in [*layouts, None]:
        if entry:
            batch.append(entry)
            if len(batch) < 8:
                continue
        if batch:
            result = c.client.request("layout", {"candidates": batch})
            for match in result["matches"]:
                try:
                    validate_layout(match["nodes"])
                except ValueError:
                    continue
                yield batch[match["index"] - 1]
            batch = []


def step(name, **args):
    return {"name": name, "arguments": args}


def task(target, action, **extra):
    return dict(mode="factory", target=target, step=action, automatic=True, reserve_inputs=True, **extra)


def issue(reason):
    return {"mode": "factory diagnosis", "reason": reason}


def transfer(entity, inventory, item, count, collect=False):
    return step(
        "collect" if collect else "supply",
        unit_number=entity["unit_number"],
        inventory=inventory,
        item=item,
        count=count,
    )


def verify_cell(key, members, network=None):
    """Never infer a working route from placement or force-wide counters."""
    if key in LINES:
        receiver, drill = members
        target = drill.get("drop_target") or {}
        return bool(receiver.get("unit_number") and target.get("unit_number") == receiver["unit_number"])
    machine = members[-1]
    if key in SECONDARY:
        return machine.get("name") == FURNACE and contents(machine, "fuel") is not None
    if key == SILO:
        return (
            machine.get("name") == SILO
            and machine.get("electric_network_id") == network
            and powered(machine)
        )
    return (
        machine.get("recipe") == key
        and powered(machine)
        and machine.get("electric_network_id") == network
    )


def batch_inputs(recipe, count, machine):
    if (
        not recipe["enabled"]
        or recipe["name"] not in AUTOMATED
        or machine.get("recipe") != recipe["name"]
        or not powered(machine)
        or machine.get("force") != "player"
        or machine.get("name") != ASSEMBLER
        or not set(recipe["categories"]).intersection(("crafting", "advanced-crafting"))
        or len(recipe["products"]) != 1
        or recipe["products"][0]["name"] != recipe["name"]
        or any(i.get("type", "item") != "item" for i in recipe["ingredients"])
    ):
        raise ValueError("Expected a powered assembler with the exact enabled item recipe")
    loaded = contents(machine, "crafter_input")
    output = contents(machine, "crafter_output")
    if (
        loaded is None
        or output is None
        or any(output.values())
        or machine.get("status_name") == "working"
    ):
        raise ValueError("Recheck machine buffers and collect existing output first")
    return {
        i["name"]: i["amount"] * count - loaded[i["name"]]
        for i in recipe["ingredients"]
        if i["amount"] * count > loaded[i["name"]]
    }


def patch(c, ore):
    group = (c.client.request("resources", {"name": ore, "radius": 512})["resources"] or {}).get(ore, {})
    nearest = group.get("nearest") or []
    if not nearest:
        return []
    # Survey the entire 2x2 footprint, including other resource types.
    tiles = c.client.request(
        "scan", {"type": "resource", "center": nearest[0]["position"], "radius": 8, "limit": 500}
    )["entities"]
    return [
        t
        for t in tiles
        if t["name"] == ore
        and t.get("amount", 0) > 0
        and not any(
            other["name"] != ore
            and all(abs(other["position"][k] - t["position"][k]) <= 1 for k in ("x", "y"))
            for other in tiles
        )
    ]


def registration(c, args):
    """Protect a cell on its first confirmed extraction. No overlap with old modules."""
    modules = c.observation.get("modules") or {}
    for key, units in c.state.get("factory_cells", {}).items():
        unit = args["unit_number"]
        if unit not in units or args["item"] != LINES.get(key, key):
            continue
        if any(unit in m["entities"] for m in modules.values()):
            return
        refs = [{"unit_number": u} for u in units]
        members = c.client.request("spatial", {"entities": refs})["nodes"]
        if [e["unit_number"] for e in members] != units:
            return
        bounds = [
            fn(e["bounds"][corner][axis] for e in members)
            for fn, corner in ((min, "left_top"), (max, "right_bottom"))
            for axis in ("x", "y")
        ]
        for m in modules.values():
            b = m["bounds"]
            if not (bounds[2] < b[0] or bounds[3] < b[1] or bounds[0] > b[2] or bounds[1] > b[3]):
                return
        return dict(
            id="factory-" + key + "-" + str(unit),
            purpose="Produce " + args["item"],
            entities=refs,
            bounds=bounds,
            ports={"output": unit},
        )


class Factory:
    def __init__(self, c, recipes, stock, failed, gather, manual):
        self.c, self.stock, self.recipes = c, stock, recipes
        self.enabled = {r["name"]: r for r in recipes if r.get("enabled")}
        self.failed, self.gather, self.manual = failed, gather, manual
        self.cells = c.state.get("factory_cells", {})
        self.machines = {}
        self.secondary = {}
        self.lines = {}
        self.poles = []
        self.network = None

    def read(self):
        plant = self.c.state.get("steam_plant") or {}
        if plant.get("lab"):
            lab = live_part(self.c, "lab", "lab")
            if powered(lab):
                self.network = lab["electric_network_id"]
        ids = list(plant.get("members", {}).values())
        for units in self.cells.values():
            ids.extend(units)
        if not ids:
            return
        refs = [{"unit_number": u} for u in dict.fromkeys(ids)]
        nodes = [
            node
            for i in range(0, len(refs), 24)
            for node in self.c.client.request("spatial", {"entities": refs[i : i + 24]})["nodes"]
        ]
        parts = {e["unit_number"]: e for e in nodes if e.get("force") == "player"}
        if self.network is not None:
            self.poles = [
                e
                for e in parts.values()
                if e["name"] == POLE and e.get("electric_network_id") == self.network
            ]
        for key, units in self.cells.items():
            group = [parts.get(u) for u in units]
            expected = (
                [CHEST if key == "fuel" else FURNACE, DRILL]
                if key in LINES
                else ([POLE] if len(group) == 2 else []) + [ASSEMBLER]
            )
            if key in SECONDARY:
                expected = [FURNACE]
            if [e and e["name"] for e in group] != expected:
                return issue("Inspect partial installation for " + key + " before rebuilding")
            if not verify_cell(key, group, self.network):
                return issue("Inspect live drill outlet or assembler recipe and power for " + key)
            if key in LINES:
                self.lines[key] = group
            elif key in SECONDARY:
                self.secondary[key] = group[0]
            else:
                self.machines[key] = group[-1]

    def survey(self, resource):
        # Walk a bounded spiral around spawn. Charting comes from the character,
        # never a privileged scan of the generated world.
        visited = self.c.state.get("factory_survey", [])
        here = self.c.observation["character"]["position"]
        for radius in range(48, 481 if resource == "crude-oil" else 145, 48):
            options = [
                (x, y)
                for x in range(-radius, radius + 1, 48)
                for y in range(-radius, radius + 1, 48)
                if max(abs(x), abs(y)) == radius
            ]
            for x, y in sorted(options, key=lambda p: (p[0] - here["x"]) ** 2 + (p[1] - here["y"]) ** 2):
                if [x, y] in visited or (x - here["x"]) ** 2 + (y - here["y"]) ** 2 < 16:
                    continue
                walk = step("explore", position=dict(x=x, y=y))
                if not self.failed(self.c, walk):
                    return task("survey for " + resource, walk, survey=[x, y])
        return issue("No usable " + resource + " within starter survey. Inspect a new frontier.")

    def fuel(self, count):
        if "fuel" in self.lines:
            chest, _ = self.lines["fuel"]
            inv = next((i for i in chest["inventories"] if inventory_counts(i["items"])["coal"]), None)
            if inv:
                n = inventory_counts(inv["items"])["coal"]
                return task("coal reserve", transfer(chest, inv["name"], "coal", min(40, n), True))
        action = self.gather(self.c, "coal", max(6, count))
        if action:
            return task("starter fuel", action)
        return self.survey("coal")

    def service(self):
        for key, group in self.lines.items():
            for e in reversed(group):
                if e["name"] == CHEST:
                    continue
                fuel = contents(e, "fuel")
                if fuel is None:
                    return issue("Missing fuel inventory for " + key)
                if e["status_name"] == "no_minable_resources":
                    return issue("Depleted mining site at " + key + ". Survey another patch.")
                if not fuel and e["status_name"] == "no_fuel":
                    if not self.stock["coal"]:
                        return self.fuel(12)
                    return task(key + " fuel", transfer(e, "fuel", "coal", min(10, self.stock["coal"])))
        return None

    def make(self, item, target):
        """Schedule one dependency. Credit pending batches only for planning.
        Dispatch still requires all direct inputs in the character inventory.
        """
        pending = Counter()
        ready = []
        for product, e in self.machines.items():
            out = contents(e, "crafter_output")
            loaded = contents(e, "crafter_input")
            if out is None or loaded is None:
                return issue("Check assembler buffers for " + product)
            recipe = self.enabled[product]
            if e.get("status_name") == "working":
                n = min(loaded[i["name"]] // i["amount"] for i in recipe["ingredients"])
                pending[product] = (n + 1) * recipe["products"][0]["amount"]
            if out[product]:
                pending[product] += out[product]
                if not e.get("status_name") == "working":
                    ready.append(transfer(e, "crafter_output", product, out[product], True))
        if ready:
            return task("machine output", ready[0])
        recipes = self.recipes
        if "solid-fuel-from-light-oil" in self.enabled:
            recipes = [
                r
                for r in recipes
                if not r["name"].startswith("solid-fuel-from-")
                or r["name"] == "solid-fuel-from-light-oil"
            ]
        plan = material_plan(item, target, recipes, self.stock + pending)
        if plan["blocked"]:
            return None
        if plan["shortages"].get("coal"):
            return self.fuel(plan["shortages"]["coal"])
        if plan["shortages"].get("stone"):
            action = self.gather(self.c, "stone", max(10, plan["shortages"]["stone"]))
            return task(item, action) if action else self.survey("stone")
        if not plan["steps"] and not pending:
            action = (
                self.gather(self.c, item, plan["shortages"].get(item, 0)) if plan["shortages"] else None
            )
            return task(item, action) if action else None
        for entry in plan["steps"]:
            product = entry["recipe"]
            if product in (IRON, COPPER):
                lines = [group for key, group in self.lines.items() if LINES[key] == product]
                if lines:
                    options = [(contents(e, "crafter_output")[product], e) for e, _ in lines]
                    n, receiver = max(options, key=lambda pair: pair[0])
                    if n >= min(10, entry["crafts"]):
                        return task(item, transfer(receiver, "crafter_output", product, min(50, n), True))
                    pending[product] += entry["crafts"]
                    continue
            recipe = self.enabled[product]
            if product in SECONDARY:
                unit = self.secondary.get(product)
                if not unit:
                    if not self.stock[FURNACE]:
                        return self.make(FURNACE, 1)
                    sites = self.c.client.request("build_sites", {"item": FURNACE, "radius": 8})["sites"]
                    return self.build(product, ([part(FURNACE, **s["position"])] for s in sites))
                out = contents(unit, "crafter_output")
                if out and out[product]:
                    return task(item, transfer(unit, "crafter_output", product, out[product], True))
                if unit.get("status_name") == "working":
                    return self.background(Counter({product: 1}))
                source = SECONDARY[product]
                n = min(4, entry["crafts"])
                cost = n * recipe["ingredients"][0]["amount"]
                if self.stock[source] < cost:
                    if source in pending:
                        continue
                    return self.make(source, cost)
                if self.stock["coal"] < 2:
                    return self.fuel(8)
                return task(
                    item,
                    step(
                        "smelt",
                        unit_number=unit["unit_number"],
                        ore=source,
                        product=product,
                        count=n,
                        fuel="coal",
                        fuel_count=2,
                    ),
                )
            if set(entry["categories"]).intersection(("chemistry", "crafting-with-fluid")):
                return operate(self, recipe, recipe["products"][0]["name"], entry["crafts"])
            if product in self.machines:
                machine = self.machines[product]
                if pending[product]:
                    continue
                count = min(
                    entry["crafts"], 20, *(max(1, 50 // i["amount"]) for i in recipe["ingredients"])
                )
                recipe = self.enabled[product]
                need = batch_inputs(recipe, count, machine)
                if need and all(self.stock[k] >= n for k, n in need.items()):
                    return task(
                        item,
                        step(
                            "run_batch", unit_number=machine["unit_number"], recipe=product, count=count
                        ),
                    )
                continue
            if product in AUTOMATED and ASSEMBLER in self.enabled and self.poles:
                # A kit may need parts that have no dedicated producer yet.
                # Science itself is never a kit ingredient.
                if item not in (ASSEMBLER, DRILL, POLE):
                    return self.install_assembler(product)
            inputs = self.enabled[product]["ingredients"]
            if any(
                i["name"] in self.enabled and self.stock[i["name"]] < i["amount"] * entry["crafts"]
                for i in inputs
            ):
                continue
            action = self.manual(
                self.c,
                self.recipes,
                self.stock,
                product,
                self.stock[product] + entry["crafts"] * self.enabled[product]["products"][0]["amount"],
            )
            if action and action["name"] == "craft" and action["arguments"]["recipe"] != product:
                continue
            if action:
                if (
                    action["name"] == "gather"
                    and action["arguments"]["resource"] == "coal"
                    and "fuel" in self.lines
                ):
                    return self.fuel(action["arguments"]["count"])
                return task(item, action, bootstrap=item)
        if pending:
            return self.background(pending)
        return None

    def background(self, pending):
        # Stock up during longer machine jobs. Do not count work in flight as inventory.
        for key, (receiver, _) in self.lines.items():
            product = LINES[key]
            if product == "coal":
                if self.stock["coal"] < 12 and any(
                    inventory_counts(i["items"])["coal"] >= 12 for i in receiver["inventories"]
                ):
                    return self.fuel(12)
                continue
            n = contents(receiver, "crafter_output")[product]
            if n >= 20 and self.stock[product] < 60:
                return task("plate reserve", transfer(receiver, "crafter_output", product, n, True))
        # Do not let another productive machine mask a stuck line.
        watched = {}
        for product in pending:
            units = [pair[0] for key, pair in self.lines.items() if LINES[key] == product]
            if product in self.machines:
                units.append(self.machines[product])
            if product in self.secondary:
                units.append(self.secondary[product])
            watched[product] = [
                dict(
                    unit=e["unit_number"],
                    output=contents(e, "crafter_output")[product],
                    progress=round(e.get("crafting_progress", 0), 3),
                )
                for e in units
            ]
        state = self.c.state.setdefault("factory_watch", {})
        tick = self.c.observation["tick"]
        for product, sample in watched.items():
            previous = state.get(product, {})
            if previous.get("sample") != sample or tick - previous.get("checked", 0) > 600:
                state[product] = {"sample": sample, "since": tick}
            record = state[product]
            record["checked"] = tick
            if tick - record["since"] >= 3600:
                return issue(
                    "No machine output or cycle progress for 60s on "
                    + product
                    + ". Inspect this unit for fuel, power, inputs and output space."
                )
        return {
            "mode": "machine output",
            "machine_wait": True,
            "pending": dict(pending),
            "reason": "Running machines for " + ", ".join(pending),
        }

    def build(self, key, layouts):
        for entities in projected(self.c, layouts):
            if key in LINES:
                for e in entities:
                    if e["item"] != CHEST:
                        e["inputs"] = [
                            dict(inventory="fuel", item="coal", count=6 if e["item"] == DRILL else 3)
                        ]
            elif key not in SECONDARY and key != SILO:
                if entities[0]["item"] == POLE and not self.stock[POLE]:
                    return self.make(POLE, 1)
                entities[-1]["recipe"] = key
            action = step(
                "build_cell",
                entities=entities,
                checks=[dict(kind="factory_route", cell=key)],
            )
            if not self.failed(self.c, action):
                return task(key, action, cell=key, network=self.network)
        return issue("No accessible footprint for " + key + ". Inspect terrain and protected modules.")

    def install_assembler(self, product):
        # The first three machines can make the next machines' parts.
        for intermediate in PRODUCTS[:3]:
            if intermediate not in self.machines and intermediate in self.enabled:
                product = intermediate
                break
        if not self.stock[ASSEMBLER]:
            return self.make(ASSEMBLER, 1)
        return self.build(product, assembly_layouts(self.poles))

    def expand(self):
        """Commission basic capacity before mass-producing research supplies."""
        for key, product in LINES.items():
            if key in self.lines:
                continue
            ore = product.replace("-plate", "-ore")
            tiles = patch(self.c, ore)
            if not tiles:
                if key == "iron" or self.lines:
                    return self.survey(ore)
                continue
            if not self.stock[DRILL]:
                if not self.lines and not self.c.observation.get("diagnostics", {}).get("blockers"):
                    return None
                return self.make(DRILL, 1)
            receiver = CHEST if key == "fuel" else FURNACE
            if not self.stock[receiver]:
                return self.make(receiver, 1)
            if self.stock["coal"] < (6 if key == "fuel" else 9):
                return self.fuel(12)
            return self.build(
                key, mine_layouts(sorted(tiles, key=lambda t: -t["amount"])[:16], key == "fuel")
            )
        return None
