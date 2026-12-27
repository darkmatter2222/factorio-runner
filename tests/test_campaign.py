import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_autonomy import Game
from test_factory_first import inv, machine
from test_prerequisites import recipe

from factorio_runner.autonomy.campaign import PART, SILO, audit, endgame, operate
from factorio_runner.autonomy.controller import Controller
from factorio_runner.autonomy.factory import Factory, batch_inputs
from factorio_runner.autonomy.runtime import run
from factorio_runner.config import load, write_json
from factorio_runner.locking import file_lock
from factorio_runner.sessions import fresh_logs, switch_world


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.r = self.root / "runtime"
        self.cfg = dict(world_id="old", seed=33, game_version="2.1.28", binary="test")
        write_json(self.root / "runner.local.json", self.cfg)
        write_json(self.r / "controller-state.json", {"world_id": "old"})
        (self.r / "server/saves").mkdir(parents=True)
        (self.r / "server/saves/save.zip").write_bytes(b"old save")
        (self.r / "player.log").write_text("old log")

    def test_fresh_logs_keep_receipts_and_state(self):
        for name in (
            "player.jsonl.1",
            "events.jsonl",
            "controller-events.jsonl",
            "last-model-error.json",
        ):
            (self.r / name).write_text("old")
        fresh_logs(self.root)
        dest = next((self.r / "runs").iterdir())
        self.assertEqual(len(list(dest.iterdir())), 5)
        self.assertFalse((self.r / "player.log").exists())
        self.assertTrue((self.r / "controller-state.json").exists())
        self.assertEqual((self.r / "server/saves/save.zip").read_bytes(), b"old save")

    def test_contending_run_cannot_rotate_logs(self):
        with (
            file_lock(self.r / "controller.guard"),
            self.assertRaisesRegex(RuntimeError, "controller.guard"),
        ):
            run(SimpleNamespace(check=False), self.root)
        self.assertEqual((self.r / "player.log").read_text(), "old log")

    def test_no_switch_on_check_or_attach(self):
        for check in (True, False):
            with self.assertRaises(ValueError):
                run(SimpleNamespace(check=check, attach=not check, new_world=True), self.root)
        self.assertEqual(load(self.root), self.cfg)

    @patch("factorio_runner.sessions.binary_version", return_value="2.1.28")
    @patch("factorio_runner.restart.stop_for_checkpoint", return_value=None)
    def test_isolation(self, stop, version):
        cfg, archive = switch_world(self.root, self.cfg)
        self.assertNotEqual(cfg["world_id"], "old")
        self.assertNotEqual(cfg["seed"], 33)
        self.assertEqual(load(archive), self.cfg)
        self.assertFalse((self.r / "controller-state.json").exists())
        self.assertEqual((archive / "server/saves/save.zip").read_bytes(), b"old save")

    @patch("factorio_runner.sessions.binary_version", return_value="2.1.28")
    @patch("factorio_runner.restart.stop_for_checkpoint", return_value=None)
    def test_rollback_on_config_failure(self, stop, version):
        def fail(path, value):
            if path == self.root / "runner.local.json":
                raise OSError("locked")
            write_json(path, value)

        with patch("factorio_runner.sessions.write_json", side_effect=fail), self.assertRaises(OSError):
            switch_world(self.root, self.cfg)
        self.assertEqual(load(self.root), self.cfg)
        self.assertTrue((self.r / "controller-state.json").exists())
        self.assertTrue((self.r / "server/saves/save.zip").exists())


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.silo = recipe(SILO, {"steel-plate": 1000})
        self.part = recipe(PART, {"processing-unit": 10}, 1, "rocket-building")
        self.c = SimpleNamespace(state={}, client=Mock())
        self.f = Factory(self.c, [self.silo, self.part], Counter(), None, None, None)

    def test_shared_technology_counted_once_and_unresolved_reported(self):
        techs = [
            dict(
                name=n,
                prerequisites=parents,
                count=10,
                enabled=True,
                ingredients=[dict(name="red", amount=1)],
            )
            for n, parents in [(SILO, ["a", "b"]), ("a", ["shared"]), ("b", ["shared"]), ("shared", [])]
        ]
        rec = [
            self.silo,
            self.part,
            recipe("red", {"copper-ore": 2}, 2),
            recipe("steel-plate", {"iron-ore": 5}),
        ]
        a = audit(techs, rec, dict(tick=50))
        self.assertEqual(a["science"]["red"], 40)
        self.assertEqual(a["recipe_cycles"][PART], 100)
        self.assertEqual(a["raw_inputs"], {"iron-ore": 5000, "copper-ore": 40})
        self.assertEqual(a["unresolved"], ["processing-unit"])

    def test_advanced_crafting_engine(self):
        e = machine(8, "assembling-machine-1", "engine-unit")
        r = recipe("engine-unit", {"pipe": 2, "steel-plate": 1}, 1, "advanced-crafting")
        self.assertEqual(batch_inputs(r, 5, e), {"pipe": 10, "steel-plate": 5})

    def test_silo_supply_readiness_and_launch(self):
        self.f.stock["steel-plate"] = 1000
        self.assertEqual(endgame(self.f)["step"]["arguments"], dict(recipe=SILO, count=1))
        self.c.state["production_units"] = {PART: 9}
        e = machine(9, SILO, PART)
        self.c.client.request.return_value = e
        inv(e)["crafter_input"]["processing-unit"] = 32
        self.f.stock["processing-unit"] = 100
        action = endgame(self.f)["step"]
        self.assertEqual(action["name"], "supply")
        self.assertEqual(action["arguments"]["count"], 18)
        e["status_name"] = "waiting_to_launch_rocket"
        self.assertEqual(endgame(self.f)["step"], dict(name="launch", arguments=dict(unit_number=9)))
        e["force"] = "enemy"
        self.assertNotIn("step", endgame(self.f))

    def test_launch_evidence_must_be_new_and_from_our_silo(self):
        with TemporaryDirectory() as root:
            c = Controller(Game(), root)
            c.state["active"] = dict(arguments=dict(unit_number=9), baseline=dict(launch_count=1))
            rows = [dict(silo=9), dict(silo=10)]
            c.client.request = lambda op: dict(launches=rows)
            check = dict(kind="launches", delta=1)
            self.assertFalse(c.check(check)["passed"])
            rows.append(dict(silo=9))
            self.assertTrue(c.check(check)["passed"])

    def test_fluid_blocker_then_machine_output(self):
        r = recipe("lubricant", {"heavy-oil": 10}, 1, "chemistry")
        r["ingredients"][0]["type"] = "fluid"
        self.c.state["production_units"] = {"lubricant": 5}
        e = machine(5, "chemical-plant", "lubricant")
        self.c.client.request.return_value = e
        self.assertEqual(operate(self.f, r, "lubricant", 3)["missing_fluid"], "heavy-oil")
        r = recipe("sulfur", {"water": 30}, 2, "chemistry")
        self.c.state["production_units"]["sulfur"] = 5
        e["recipe"] = "sulfur"
        inv(e)["crafter_output"]["sulfur"] = 4
        self.assertEqual(operate(self.f, r, "sulfur", 3)["step"]["name"], "collect")

    def test_output_meter_ignores_inventory_and_handles_late_poll(self):
        from factorio_runner.autonomy.campaign import OutputMeter

        meter = OutputMeter()
        self.assertIsNone(meter.update(dict(tick=0, production={"iron-plate": 2})))
        sample = meter.update(dict(tick=7200, production={"iron-plate": 42}))
        self.assertEqual(sample["per_minute"], {"iron-plate": 20})
        sample = meter.update(
            dict(tick=10800, production={"iron-plate": 42}, character={"inventory": {"iron-plate": 100}})
        )
        self.assertEqual(sample["per_minute"], {})
        self.assertEqual(sample["quiet_seconds"], 60)
