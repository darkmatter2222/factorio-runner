"""Compact live state plus selected, explicitly non-authoritative intent."""
import json
from .config import ROOT
from .client import Client
from .memory import Memory


def briefing(root=ROOT):
    client=Client(root)
    hello=client.request('hello')
    observation=client.request('observe')
    memory=Memory(root)
    try:
        notes=memory.get(hello['world_id'])
    finally:memory.db.close()
    selected={}
    for key in ('work-order','current-task','deferred-issues'):
        if key in notes:
            if len(json.dumps(notes[key]))<=4000:selected[key]=notes[key]
            else:selected[key]={'omitted':'Record exceeds compact briefing budget; replace with a concise note.'}
    from .orders import order_summary
    return {'work_orders':order_summary(root,hello['world_id']),'live':observation,'intent_not_evidence':selected,
            'playbook_index':'docs/GAME_INDEX.md',
            'next':'Choose one measurable work order. Resolve an actionable prerequisite before reopening a deferred theory.'}
