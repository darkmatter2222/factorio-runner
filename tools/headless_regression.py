"""Exercise the shipped Lua bridge in a disposable Factorio 2.1.28 benchmark."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from factorio_runner.autonomy.steam import template
from factorio_runner.autonomy.factory import mine_layouts, assembly_layouts
from factorio_runner.autonomy.prerequisites import next_step
from factorio_runner.lifecycle import prepare, base_command


def verify_recovery(snapshot):
    """Replay the real depleted plant observation into the Python planner."""
    parts = {snapshot[k]["unit_number"]:snapshot[k] for k in ("lab", "boiler")}

    def read(op, args=None):
        if op != "entity":
            raise RuntimeError(f"Expected a fuel check before {op}")
        return parts[args["unit_number"]]

    plant = dict(status="verified", lab=snapshot["lab"]["unit_number"],
                 boiler=snapshot["boiler"]["unit_number"], generator=snapshot["generator"])
    controller = SimpleNamespace(client=SimpleNamespace(request=read),
                                 observation=dict(character=dict(inventory=dict(coal=snapshot["coal"]))),
                                 state=dict(steam_plant=plant))
    plan = next_step(controller)
    expected = dict(name="supply", arguments=dict(unit_number=plant["boiler"], inventory="fuel",
                                                  item="coal", count=snapshot["coal"]))
    if plan.get("step") != expected or not plan.get("automatic"):
        raise RuntimeError(f"Unexpected outage plan {plan}")
    print("PASS Python planner selected the tested boiler transfer from real outage telemetry")


def run(binary):
    binary = str(Path(binary).resolve(strict=True))
    version = subprocess.check_output([binary, "--version"], text=True).splitlines()[0]
    if "2.1.28 " not in version or "headless" not in version:
        raise SystemExit(f"Expected the 2.1.28 headless executable, got {version}")
    print(version)
    with tempfile.TemporaryDirectory(prefix="runner-test-") as tmp:
        root = Path(tmp)
        shutil.copytree(ROOT / "bridge/factorio-runner", root / "bridge/factorio-runner")
        cfg = dict(binary=binary, game_version="2.1.28", seed=222222)
        prepare(root, cfg)
        mods = root / "runtime/mods"
        probe = mods / "runner-test_0.1.0"
        probe.mkdir()
        (probe / "info.json").write_text(json.dumps(dict(
            name="runner-test", title="Disposable runner regression", author="Runner",
            version="0.1.0", factorio_version="2.1", dependencies=["base", "factorio-runner"])))
        # This site was projected by the live bridge on the default seed.
        parts = template(dict(position=dict(x=58.5, y=-27.5), direction=0), -1, 0)
        source = Path(__file__).with_name("headless_fixture.lua").read_text(encoding="utf8")
        # Select a layout beside the powered lab without colliding with the radar.
        site = next(group for group in assembly_layouts([parts[-2]])
                    if group[-1]["position"]==dict(x=45.5,y=-23.5))
        tile = dict(position=dict(x=-.5,y=-.5),amount=100)
        outlets = [next(layout for layout in mine_layouts([tile],coal)
                        if layout[-1]["direction"]==direction)
                   for coal in (True,False) for direction in (0,4,8,12)]
        source = source.replace("@ASSEMBLER@", json.dumps(site)).replace("@OUTLETS@",json.dumps(outlets))
        (probe / "control.lua").write_text(source.replace("@LAYOUT@", json.dumps(parts)), encoding="utf8")
        manifest = mods / "mod-list.json"
        data = json.loads(manifest.read_text())
        data["mods"].append(dict(name="runner-test", enabled=True))
        manifest.write_text(json.dumps(data))
        save = str(root / "exercise.zip")
        for args in (["--create", save, "--map-gen-settings", str(root / "runtime/map-gen.json")],
                     ["--benchmark", save, "--benchmark-ticks", "14500", "--benchmark-runs", "1"]):
            result = subprocess.run(base_command(root, cfg) + args, cwd=root, timeout=180,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, errors="replace", stdin=subprocess.DEVNULL)
            lines = result.stdout.splitlines()
            recovered = False
            for line in lines:
                if "RUNNER_OUTAGE " in line:
                    verify_recovery(json.loads(line.split("RUNNER_OUTAGE ", 1)[1]))
                    recovered = True
                if "RUNNER_TEST " in line:
                    print(line.split("RUNNER_TEST ", 1)[1])
            if result.returncode or (args[0] == "--benchmark" and (not recovered or "RUNNER_TEST PASS" not in result.stdout)):
                raise SystemExit("\n".join(lines[-28:]) or "Engine failed without a result")


def server_run(binary, factory=False, fire=False):
    """Use normal controller actions and the starter kit in a second world."""
    import socket
    import time
    from factorio_runner.config import initialize, write_json
    from factorio_runner.client import Client
    from factorio_runner.autonomy.controller import Controller
    from factorio_runner.factory_plan import inventory_counts
    from factorio_runner.lifecycle import start
    from factorio_runner.restart import restart, owned_process, terminate_owned

    def port(kind):
        with socket.socket(socket.AF_INET, kind) as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def drive(name, task=None, **args):
        controller.submit(name, args, "Headless regression " + name, prerequisite=task)
        deadline = time.monotonic() + 120
        while controller.state["active"]:
            controller.tick()
            if controller.state["paused"] or time.monotonic() >= deadline:
                raise RuntimeError(f"{name} paused or timed out")
            time.sleep(.5 if fire and not controller.state.get("defense") else .15)
        row = controller.state["history"][-1]
        if row["status"] != "completed":
            raise RuntimeError(str(row))
        print("Completed", name, flush=True)

    def gather(name, amount):
        options = client.request("resources", {"name": name})["resources"][name]["nearest"]
        target = max(options, key=lambda tile: tile["amount"])
        drive("gather", resource=name, position=target["position"], count=amount)

    with tempfile.TemporaryDirectory(prefix="runner-server-") as tmp:
        root = Path(tmp)
        shutil.copytree(ROOT / "bridge/factorio-runner", root / "bridge/factorio-runner")
        cfg = initialize(root, binary=binary)
        cfg.update(game_port=port(socket.SOCK_DGRAM), rcon_port=port(socket.SOCK_STREAM))
        if fire:
            cfg.update(seed=567108927)
            # Only the temporary mod copy gets this fixture. Place the vanilla
            # crash flame on the route, then force contact during coal mining.
            with (root/"bridge/factorio-runner/control.lua").open("a") as f:
                f.write("""
script.on_nth_tick(3,function()
  local s=storage.runner
  if not s then return end
  local c=s.character
  if not storage.fixture then
    c.surface.create_entity{name="crash-site-fire-flame",position={-20.1,-2.37}}
    storage.fixture=1
  elseif storage.fixture==1 and s.job and s.job.kind=="mine" and s.job.status=="running" then
    c.surface.create_entity{name="crash-site-fire-flame",position=c.position}
    storage.fixture=2
  end
end)
""")
        write_json(root / "runner.local.json", cfg)
        metadata = root / "runtime/server-process.json"
        try:
            first = start(root, controller=True)["hello"]
            client = Client(root, controller=True)
            controller = Controller(client, root)
            if fire:
                events=[]
                from factorio_runner.autonomy.stream import describe
                def capture(event):
                    events.append(event)
                    message=describe(event)
                    if message:print(message,flush=True)
                controller.emit_callback=capture
                hp=controller.observation['character']['health']
                # Headless spawn has less charted area than a joined viewer.
                drive('navigate',position=dict(x=-34,y=-3))
                drive('gather', resource='coal',position=dict(x=-52.5,y=-3.5),count=12)
                clears=[e for e in events if e['event']=='safe_again']
                if len(clears)<2 or clears[0]['health']!=hp or not any(
                        e.get('reason')=='Detouring around fire' for e in events):
                    raise RuntimeError('Did not avoid the first flame and escape the second')
                if not any(e['event']=='danger' and e['health']<hp for e in events):
                    raise RuntimeError('No damage observed during forced contact')
                if (not any(e['event']=='resource_retargeted' for e in events)
                        or any(e['event'] in ('paused','action_rejected_without_effect') for e in events)
                        or inventory_counts(controller.observation['character']['inventory'])['coal']!=12):
                    raise RuntimeError('Expected safe retargeting and exactly 12 coal without rejections')
                print('PASS fire detour, damage escape and coal mining',[(e['event'],e.get('health'),e['tick'])
                      for e in events if e['event'] in ('danger','safe_again','evading')])
                return
            if factory:
                drive("navigate", position=dict(x=-20,y=25))
                time.sleep(2.2)
                gather("coal",9)
                drive("navigate", position=dict(x=-46,y=-23))
                time.sleep(2.2)
                controller.tick()
                plan=next_step(controller)
                if plan.get("cell")!="iron":
                    raise RuntimeError(f"Expected a starter iron line, got {plan}")
                drive("build_cell",task=plan,**plan["step"]["arguments"])
                furnace,drill=controller.state["factory_cells"]["iron"]
                deadline=time.monotonic()+25
                while time.monotonic()<deadline:
                    machine=client.request("entity",dict(unit_number=furnace))
                    output=next(i for i in machine["inventories"] if i["name"]=="crafter_output")
                    if inventory_counts(output["items"])["iron-plate"]:
                        break
                    time.sleep(.5)
                take=dict(mode="factory",target="iron-plate")
                drive("collect",task=take,unit_number=furnace,inventory="crafter_output",item="iron-plate",count=1)
                restart(root)
                other=Controller(Client(root,controller=True),root)
                module=other.observation["modules"]["factory-iron-"+str(furnace)]
                if (other.state["factory_cells"]["iron"]!=[furnace,drill] or module["entities"]!=[furnace,drill]
                        or inventory_counts(other.observation["character"]["inventory"])["iron-plate"]!=9):
                    raise RuntimeError("Factory output or module identity did not survive restart")
                print("PASS autonomous drill placement, direct furnace feed, machine output, protection and restart")
                from factorio_runner.autonomy.campaign import audit
                census=audit(other.client.request("technology"),other.client.request("recipes"),other.observation)
                if (census["unresolved"] or census["missing_definitions"]
                        or census["recipe_cycles"].get("rocket-part")!=100
                        or "utility-science-pack" not in census["science"]):
                    raise RuntimeError(f"Incomplete campaign graph {census}")
                print("PASS live rocket dependencies and five-science budget")
                switched=start(root,new_world=True)
                archive=Path(switched["archive"])
                if (switched["hello"]["world_id"]==first["world_id"]
                        or not (archive/"controller-state.json").exists()
                        or not list((archive/"server/saves").glob("runner-upgrade*.zip"))
                        or (root/"runtime/controller-state.json").exists()):
                    raise RuntimeError("World switch did not isolate the controller and checkpoint")
                if restart(root)["hello"]["world_id"]!=switched["hello"]["world_id"]:
                    raise RuntimeError("New world did not persist across restart")
                print("PASS fresh world, saved archive and second restart")
                return
            drive("craft", recipe="iron-gear-wheel", count=2)
            drive("navigate", position=dict(x=-20, y=25))
            time.sleep(2.2)  # complete the 120-tick survey interval
            gather("coal", 3)
            drive("navigate", position=dict(x=-46, y=-23))
            time.sleep(2.2)
            gather("iron-ore", 4)
            position = client.request("build_sites", {"item":"stone-furnace"})["sites"][0]["position"]
            inputs = [dict(inventory="fuel", item="coal", count=1),
                      dict(inventory="crafter_input", item="iron-ore", count=2)]
            drive("build_cell", entities=[dict(item="stone-furnace", position=position, inputs=inputs)],
                  checks=[dict(kind="production", item="iron-plate", delta=2)])
            ref = dict(name="stone-furnace", position=position)
            unit = client.request("entity", ref)["unit_number"]
            drive("collect", unit_number=unit, inventory="crafter_output", item="iron-plate", count=2)
            drive("smelt", product="iron-plate", ore="iron-ore", count=2, unit_number=unit, fuel_count=1)
            before = client.request("observe")
            stock = inventory_counts(before["character"]["inventory"])
            if stock["iron-plate"] != 8 or stock["iron-gear-wheel"] != 2 or stock["iron-ore"]:
                raise RuntimeError(f"Unexpected balance {stock}")
            saved = restart(root)
            restored = Controller(Client(root, controller=True), root)
            after = restored.observation
            if (not saved["checkpoint"] or saved["hello"]["world_id"] != first["world_id"]
                    or after["tick"] < before["tick"] or after["character"] != before["character"]
                    or client.request("entity", ref)["unit_number"] != unit):
                raise RuntimeError("World, character, inventory or furnace changed across restart")
            plan = next_step(restored)
            step = plan.get("step", {})
            # This seed has no charted stone yet. The first furnace is
            # standing alone, so the next iron line needs another one.
            if (plan.get("target") != "survey for stone" or step.get("name") != "explore"
                    or after["production"].get("iron-plate") != 4):
                raise RuntimeError(f"Unexpected prerequisite after restart {plan}")
            print("PASS live RCON, 8 skills, item balance, checkpoint restart and replanning")
        finally:
            if metadata.exists():
                pid = json.loads(metadata.read_text())["pid"]
                from factorio_runner.locking import process_exists
                if process_exists(pid):
                    terminate_owned(root, cfg, owned_process(root, cfg, pid))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True)
    parser.add_argument("--server", action="store_true", help="Also test RCON gameplay and restart")
    parser.add_argument("--factory", action="store_true", help="Check autonomous installation and production on a fresh server")
    parser.add_argument("--fire", action="store_true", help="Check fire avoidance and forced contact in a temporary world")
    args = parser.parse_args()
    if args.fire:
        server_run(args.binary, fire=True)
    run(args.binary)
    if args.server:
        server_run(args.binary)

    if args.factory:
        server_run(args.binary, factory=True)
