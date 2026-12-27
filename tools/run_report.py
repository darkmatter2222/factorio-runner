"""Summarize one controller run without reading chat, credentials, or the RCON log."""

import argparse
import json
from collections import Counter
from pathlib import Path


def report(path, run=None):
    groups = {}
    bad_rows = 0
    latest = None
    with Path(path).open(encoding="utf8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                bad_rows += 1
                continue
            key = row.get("run_id")
            if not key or not row.get("time"):
                continue
            if row.get("event") == "skill_started":
                latest = key
            if run and key != run:
                continue
            if key not in groups:
                groups[key] = dict(
                    first=row["time"],
                    starts={},
                    actions=set(),
                    operations=Counter(),
                    events=Counter(),
                    seconds=Counter(),
                    completed=Counter(),
                    handcraft_gains=Counter(),
                    collected_from_cells=Counter(),
                    installations=Counter(),
                    issues=Counter(),
                )
            g = groups[key]
            g["last"] = row["time"]
            event = row["event"]
            g["events"][event] += 1
            if event == "action_started" and row["action_id"] not in g["actions"]:
                g["actions"].add(row["action_id"])
                g["operations"][row["operation"]] += 1
            if event == "skill_started":
                g["starts"][row["id"]] = row["time"]
            if event in ("skill_completed", "skill_blocked", "skill_deferred", "skill_awaiting_load"):
                start = g["starts"].pop(row["id"], None)
                if start is not None:
                    g["seconds"][row["name"]] += max(0, row["time"] - start)
                if event == "skill_completed":
                    g["completed"][row["name"]] += 1
                    if row["name"] == "craft":
                        g["handcraft_gains"].update(
                            {k: v for k, v in (row.get("inventory_delta") or {}).items() if v > 0}
                        )
                else:
                    g["issues"][row["name"]] += 1
            if event == "factory_output":
                g["collected_from_cells"][row["item"]] += row["count"]
            if event == "factory_installation" and row["status"] == "completed":
                g["installations"][row["product"]] += 1
    key = run or latest
    if key not in groups:
        raise ValueError("No matching controller run with skill starts")
    data = groups[key]
    data["elapsed_seconds"] = round(data.pop("last") - data.pop("first"), 1)
    data["seconds"] = {k: round(v, 1) for k, v in data["seconds"].most_common()}
    data["unfinished_skills"] = len(data.pop("starts"))
    data["unique_actions"] = len(data.pop("actions"))
    return dict(run_id=key, unreadable_rows=bad_rows, **data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "runtime/controller-events.jsonl",
    )
    parser.add_argument("--run", help="Exact run ID. Defaults to the last run that started a skill.")
    args = parser.parse_args()
    print(json.dumps(report(args.path, args.run), indent=2))
