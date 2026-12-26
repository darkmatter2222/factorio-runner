"""Bounded action-and-observation helper; MasterGoal owns continuation."""
import time
from .client import Client, ACTIONS


def step(operation, arguments, action_id, timeout=40, client=None):
    if operation not in ACTIONS:
        raise ValueError('step requires an action')
    if not 0 <= timeout <= 45:
        raise ValueError('timeout must be 0..45 seconds')
    client = client or Client()
    receipt = client.request(operation, arguments, action_id)
    deadline = time.monotonic() + timeout
    job = None
    while operation in ('walk', 'mine', 'approach'):
        job = client.request('job')
        if job.get('action_id') != action_id:
            break  # Never confuse a later job with the replayed action.
        if job['status'] != 'running' or time.monotonic() >= deadline:
            break
        time.sleep(.25)
    observation = client.request('observe')
    while operation == 'craft' and observation.get('character', {}).get('crafting_queue'):
        if time.monotonic() >= deadline:break
        time.sleep(.25)
        observation = client.request('observe')
    return {'action_id':action_id, 'receipt':receipt, 'job':job, 'observation':observation,
            'craft_pending':bool(observation.get('character', {}).get('crafting_queue')),
            'note':'Receipt confirms submission. Check job status and inventory; timeout does not cancel or repeat the action.'}
