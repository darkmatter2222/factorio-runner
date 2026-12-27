"""Regression of the overnight red/green production loop, using fake machine ticks."""

import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from test_autonomy import Game
from test_prerequisites import recipe

from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.factory import (
    ASSEMBLER,
    CHEST,
    COPPER,
    DRILL,
    FURNACE,
    GREEN,
    IRON,
    LINES,
    POLE,
    PRODUCTS,
    RED,
    Factory,
    mine_layouts,
    patch,
    verify_cell,
)
from factorio_runner.autonomy.prerequisites import next_step

GEAR, CABLE, CIRCUIT = PRODUCTS[:3]
RECIPES = [
    recipe(IRON, {"iron-ore": 1}, 1, "smelting"),
    recipe(COPPER, {"copper-ore": 1}, 1, "smelting"),
    recipe(DRILL, {IRON: 3, GEAR: 3, FURNACE: 1}),
    recipe(FURNACE, {"stone": 5}),
    recipe(CHEST, {IRON: 8}),
    recipe(ASSEMBLER, {IRON: 9, GEAR: 5, CIRCUIT: 3}),
    recipe(POLE, {"wood": 1, CABLE: 2}, 2),
    recipe(GEAR, {IRON: 2}),
    recipe(CABLE, {COPPER: 1}, 2),
    recipe(CIRCUIT, {IRON: 1, CABLE: 3}),
    recipe("transport-belt", {IRON: 1, GEAR: 1}, 2),
    recipe("inserter", {IRON: 1, GEAR: 1, CIRCUIT: 1}),
    recipe(RED, {COPPER: 1, GEAR: 1}),
    recipe(GREEN, {"transport-belt": 1, "inserter": 1}),
]


def machine(unit, name, product=None):
    return dict(
        unit_number=unit,
        name=name,
        position=dict(x=0, y=0),
        force="player",
        recipe=product,
        energy=500,
        electric_network_id=1,
        status_name="no_ingredients",
        inventories=[
            dict(name=k, items=Counter())
            for k in ("fuel", "crafter_input", "crafter_output", "chest", "lab_input")
        ],
    )


def inv(e):
    return {i["name"]: i["items"] for i in e["inventories"]}


class Overnight:
    def __init__(self):
        self.stock = Counter({FURNACE: 2, POLE: 3, "lab": 5, "stone": 4, "wood": 2})
        self.parts = {
            17: machine(17, FURNACE),
            39: machine(39, "boiler"),
            41: machine(41, POLE),
            42: machine(42, "lab"),
        }
        inv(self.parts[39])["fuel"]["coal"] = 10
        self.cells = {}
        self.c = SimpleNamespace(
            client=self,
            state=dict(
                steam_plant=dict(
                    status="verified", lab=42, boiler=39, generator=40, members=dict(pole=41)
                ),
                factory_cells=self.cells,
            ),
            observation=dict(
                steam_layout=True,
                tick=100,
                character=dict(position=dict(x=0, y=0), inventory=self.stock),
                diagnostics=dict(blockers=[self.parts[17]]),
            ),
        )
        self.crafts = Counter()
        self.batches = Counter()

    def request(self, op, args=None):
        if op == "recipes":
            return RECIPES
        if op == "technology":
            return [
                dict(name="rocket-silo", enabled=True, prerequisites=["oil-gathering"]),
                dict(
                    name="oil-gathering",
                    enabled=True,
                    count=100,
                    research_mode="science",
                    ingredients=[dict(name=p, amount=1) for p in (RED, GREEN)],
                ),
            ]
        if op == "entity":
            return self.parts[args["unit_number"]]
        if op == "spatial":
            return dict(nodes=[self.parts[r["unit_number"]] for r in args["entities"]])
        if op == "scan":
            return {
                "entities": [
                    dict(name=k, amount=150, position=dict(x=20 * i + 0.5, y=0.5))
                    for i, k in enumerate(("coal", "iron-ore", "copper-ore", "stone"))
                ]
            }
        if op == "resources":
            name = args["name"]
            return {
                "resources": {
                    name: {"nearest": [dict(name=name, amount=100, position=dict(x=0.5, y=0.5))]}
                }
            }
        if op == "layout":
            return dict(matches=[dict(index=1, nodes=[dict(can_place=True)])])
        raise AssertionError(op)

    def cycle(self):
        self.c.observation["tick"] += 90
        for k, ids in self.cells.items():
            if k in LINES:
                output = inv(self.parts[ids[0]])["chest" if k == "fuel" else "crafter_output"]
                output[LINES[k]] = min(50, output[LINES[k]] + 4)
        plan = next_step(self.c)
        if plan.get("machine_wait"):
            return
        if not plan.get("step"):
            raise AssertionError(plan)
        args = plan["step"]["arguments"]
        name = plan["step"]["name"]
        n = args.get("count", 1)
        if name == "gather":
            self.stock[args["resource"]] += n
        elif name == "smelt":
            self.stock[args["ore"]] -= n
            self.stock[args["product"]] += n
        elif name in ("craft", "run_batch"):
            product = args["recipe"]
            r = next(r for r in RECIPES if r["name"] == product)
            for i in r["ingredients"]:
                self.stock[i["name"]] -= i["amount"] * n
            amount = n * r["products"][0]["amount"]
            if name == "craft":
                if product in self.cells:
                    raise AssertionError("Already automated " + product)
                self.crafts[product] += n
                self.stock[product] += amount
            else:
                self.batches[product] += n
                inv(self.parts[args["unit_number"]])["crafter_output"][product] += amount
        elif name in ("supply", "collect"):
            dest = inv(self.parts[args["unit_number"]])[args["inventory"]]
            if name == "supply":
                n = -n
            dest[args["item"]] -= n
            self.stock[args["item"]] += n
            if dest[args["item"]] < 0:
                raise AssertionError("Overdraw")
        elif name == "build_cell":
            if plan["cell"] in self.cells:
                raise AssertionError("Duplicate construction")
            self.cells[plan["cell"]] = []
            for part in args["entities"]:
                uid = 100 + len(self.parts)
                e = machine(uid, part["item"], part.get("recipe"))
                self.parts[uid] = e
                self.stock[part["item"]] -= 1
                if part["item"] == DRILL:
                    e["drop_target"] = dict(unit_number=uid - 1)
                for entry in part.get("inputs", []):
                    self.stock[entry["item"]] -= entry["count"]
                    inv(e)["fuel"][entry["item"]] += entry["count"]
                self.cells[plan["cell"]].append(uid)
        elif name == "research":
            return name
        else:
            raise AssertionError(name)
        if min(self.stock.values()) < 0:
            raise AssertionError("Overspent " + str(self.stock))


class FactoryFirst(unittest.TestCase):
    def test_overnight_to_both_sciences_and_reuse(self):
        world = Overnight()
        for round_number in range(2):
            for _ in range(200):
                if world.cycle() == "research":
                    break
            else:
                self.fail("Did not deliver both science packs")
            lab = inv(world.parts[42])["lab_input"]
            self.assertTrue(lab[RED] and lab[GREEN])
            self.assertEqual(set(world.cells), set(LINES) | set(PRODUCTS))
            self.assertEqual(world.crafts[RED] + world.crafts[GREEN], 0)
            self.assertEqual(world.crafts[ASSEMBLER], 7)
            self.assertTrue(all(world.batches[p] for p in PRODUCTS))
            lab.clear()

    def test_drop_target_must_be_exact_even_if_nearby(self):
        self.assertFalse(
            verify_cell("fuel", [dict(unit_number=17), dict(drop_target=dict(unit_number=18))])
        )
        groups = list(mine_layouts([dict(amount=10, position=dict(x=0.5, y=0.5))], True))
        self.assertEqual(groups[0][0]["position"], dict(x=0.5, y=-0.5))
        self.assertEqual({g[1]["direction"] for g in groups}, {0, 4, 8, 12})

    def test_partial_build_is_not_repeated(self):
        w = Overnight()
        w.cells["iron"] = [17]
        self.assertIn("partial installation", next_step(w.c)["reason"])

    def test_mixed_patch_rejected(self):
        w = Overnight()
        w.request = lambda op, args: (
            {"resources": {"coal": dict(nearest=[dict(position=dict(x=0, y=0))])}}
            if op == "resources"
            else {
                "entities": [
                    dict(name=k, amount=90, position=dict(x=i, y=0))
                    for i, k in enumerate(("coal", "stone"))
                ]
            }
        )
        self.assertFalse(patch(w.c, "coal"))

    def test_work_in_progress_is_not_available_to_spend(self):
        w = Overnight()
        gears = machine(90, ASSEMBLER, GEAR)
        gears["status_name"] = "working"
        inv(gears)["crafter_input"][IRON] = 18
        f = Factory(w.c, RECIPES, Counter({COPPER: 10}), None, None, None)
        f.machines = {GEAR: gears, RED: machine(91, ASSEMBLER, RED)}
        for _ in range(14):
            plan = f.make(RED, 10)
            w.c.observation["tick"] += 300
        self.assertIn("No machine output", plan["reason"])
        self.assertNotIn("step", plan)
        gears["crafting_progress"] = 0.5
        self.assertTrue(f.make(RED, 10)["machine_wait"])

    def test_refuel_before_more_input(self):
        w = Overnight()
        w.cells["iron"] = [17, 50]
        w.parts[50] = machine(50, DRILL)
        w.parts[50].update(drop_target=dict(unit_number=17), status_name="no_fuel")
        w.stock["coal"] = 20
        action = next_step(w.c)["step"]
        self.assertEqual(action["name"], "supply")
        self.assertEqual(action["arguments"]["unit_number"], 50)

    def test_no_bypass_through_work_order(self):
        with TemporaryDirectory() as root:
            game = Game()
            c = Controller(game, Path(root))
            c.state["factory_cells"] = {GEAR: [8]}
            for name, args in [
                ("craft", dict(recipe=GEAR, count=1)),
                (
                    "work_order",
                    dict(
                        actions=[dict(operation="craft", arguments=dict(recipe=GEAR, count=1))],
                        checks=[dict(kind="inventory", item=GEAR, minimum=1)],
                    ),
                ),
            ]:
                with self.assertRaisesRegex(ValueError, "factory production"):
                    c.submit(name, args, "Duplicate")
            self.assertFalse(game.receipts)

    def test_partial_input_reconciled_and_controller_loads_exact_deficit(self):
        with TemporaryDirectory() as root:
            game = Game()
            game.inventory[IRON] = 7
            game.entities[72] = machine(72, ASSEMBLER, GEAR)
            inv(game.entities[72])["crafter_input"][IRON] = 3
            run = game.request
            game.request = lambda op, args=None, identity=None: (
                [next(r for r in RECIPES if r["name"] == GEAR)]
                if op == "recipes"
                else run(op, args, identity)
            )
            c = Controller(game, Path(root))
            c.state["factory_cells"] = {GEAR: [72]}
            c.submit("run_batch", dict(recipe=GEAR, unit_number=72, count=5), "Make gears")
            for _ in range(4):
                c.tick()
            self.assertEqual(inv(game.entities[72])["crafter_input"][IRON], 10)
            self.assertEqual(game.inventory[IRON], 0)
            self.assertFalse(any(op == "craft" for op, _, _ in game.calls))
            game.entities[72]["energy"] = 0
            with self.assertRaises(ValueError):
                c.submit("run_batch", dict(recipe=GEAR, unit_number=72, count=1), "No power")

    def test_no_handmade_science_while_assemblers_can_be_built(self):
        with TemporaryDirectory() as root:
            c = Controller(Game(), Path(root))
            c.assembly_ready = True
            for product in (RED, GREEN, CIRCUIT):
                with self.assertRaisesRegex(ValueError, "factory production"):
                    c.submit("craft", dict(recipe=product, count=1), "Make research")
            self.assertFalse(c.client.receipts)

    def test_starter_survey_advances_without_revisiting(self):
        w = Overnight()
        f = Factory(w.c, RECIPES, w.stock, lambda *_: False, None, None)
        first = f.survey("stone")
        self.assertEqual(first["step"]["name"], "explore")
        w.c.state["factory_survey"] = [first["survey"]]
        self.assertNotEqual(f.survey("stone")["survey"], first["survey"])

    def test_repeated_catalog_reads_stay_live_and_receipts_stay_logged(self):
        import json
        from unittest.mock import Mock

        from factorio_runner.client import Client

        with TemporaryDirectory() as root:
            c = Client.__new__(Client)
            c.root = Path(root)
            (c.root / "runtime").mkdir()
            c.controller = True
            c.cfg = {"world_id": "test"}
            c.rcon = Mock()
            c.rcon.call.side_effect = [
                [{"enabled": False}],
                [{"enabled": False}],
                [{"enabled": True}],
                {},
                {},
            ]
            for i in range(3):
                self.assertEqual(c.request("recipes")[0]["enabled"], i == 2)
            for i in range(2):
                c.request("transfer", {}, "t" + str(i))
            rows = [json.loads(l) for l in (c.root / "runtime/events.jsonl").read_text().splitlines()]
            self.assertEqual(c.rcon.call.call_count, 5)
            self.assertEqual([e["action_id"] for e in rows], [None, None, "t0", "t1"])
