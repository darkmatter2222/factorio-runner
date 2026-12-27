"""Run boundaries. Call with the controller lock held."""

import json
import secrets
import uuid
from datetime import datetime, timezone

from .config import binary_version, write_json
from .locking import file_lock, process_exists


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:10]


def fresh_logs(root):
    runtime = root / "runtime"
    target = runtime / "runs" / stamp()
    with file_lock(runtime / "events.guard", timeout=10):
        for pattern in (
            "player.log",
            "player.log.[0-9]*",
            "player.jsonl",
            "player.jsonl.[0-9]*",
            "controller-events.jsonl",
            "events.jsonl",
            "last-model-error.json",
        ):
            for path in runtime.glob(pattern):
                if path.is_file():
                    target.mkdir(parents=True, exist_ok=True)
                    path.rename(target / path.name)


def switch_world(root, cfg):
    """Also requires startup lock. Never replace an unreachable live server."""
    from .restart import stop_for_checkpoint

    runtime = root / "runtime"
    if binary_version(cfg["binary"]) != cfg["game_version"]:
        raise RuntimeError("Factorio version mismatch. Existing world unchanged.")
    saved = stop_for_checkpoint(root, cfg, lambda event: None)
    meta = runtime / "server-process.json"
    if not saved and meta.exists() and process_exists(json.loads(meta.read_text())["pid"]):
        raise RuntimeError("Recorded server is still alive but unavailable. Retry when ready.")
    archive = runtime / "worlds" / stamp()
    archive.mkdir(parents=True)
    write_json(archive / "runner.local.json", cfg)
    marker = runtime / "world-switch.json"
    write_json(marker, dict(archive=str(archive), previous_world=cfg["world_id"]))
    moved = []
    new = dict(
        cfg,
        world_id=str(uuid.uuid4()),
        seed=(cfg["seed"] + 1 + secrets.randbelow(2147483646)) % 2147483647,
    )
    try:
        for path in list(runtime.iterdir()):
            if (
                path.name
                in (
                    "worlds",
                    "runs",
                    "world-switch.json",
                    "mods",
                    "viewer",
                    "rcon-password.txt",
                    "player.log",
                    "player.jsonl",
                )
                or path.suffix == ".guard"
            ):
                continue
            path.rename(archive / path.name)
            moved.append(path)
        write_json(root / "runner.local.json", new)
    except Exception:
        for path in reversed(moved):
            (archive / path.name).rename(path)
        marker.unlink()
        raise
    marker.unlink()
    return new, archive
