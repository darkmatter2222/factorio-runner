"""Single-writer, persistent bounded work orders using original action receipts."""
import json
import re
import time
from pathlib import Path
from .client import Client, ACTIONS
from .config import ROOT, write_json
from .locking import file_lock
from .steps import step
from .factory_plan import inventory_counts

ORDER_ACTIONS=ACTIONS-{'follow','unfollow','announce','register_module','checkpoint','cancel'}


def validate(actions, checks):
    if not isinstance(actions,list) or not 1<=len(actions)<=64:raise ValueError('Provide 1..64 actions')
    for action in actions:
        if set(action)!={'operation','arguments'} or action['operation'] not in ORDER_ACTIONS or not isinstance(action['arguments'],dict):
            raise ValueError('Each action requires a supported operation and arguments object')
    if not isinstance(checks,list) or not 1<=len(checks)<=16:raise ValueError('Provide 1..16 measurable postconditions')
    for check in checks:
        kind=check.get('kind')
        fields={'inventory':{'kind','item','minimum'},'technology':{'kind','name'},
                'entity':{'kind','entity','status'},'launches':{'kind','minimum'},'transferred':{'kind','action_id','minimum'}}
        if kind not in fields or set(check)!=fields[kind]:raise ValueError('Invalid postcondition shape')
        if kind in ('inventory','launches','transferred') and (isinstance(check['minimum'],bool) or not isinstance(check['minimum'],int) or check['minimum']<1):
            raise ValueError('Postcondition minimum must be positive')


def verify(client,checks,observation):
    evidence=[]
    for c in checks:
        if c['kind']=='inventory':
            actual=inventory_counts(observation['character']['inventory'])[c['item']];passed=actual>=c['minimum']
        elif c['kind']=='transferred':
            actual=client.request('action_status',{'id':c['action_id']})
            passed=actual.get('status')=='done' and actual.get('result',{}).get('moved',0)>=c['minimum']
        elif c['kind']=='launches':
            actual=len(client.request('evidence')['launches']);passed=actual>=c['minimum']
        elif c['kind']=='technology':
            actual=client.request('technology',{'name':c['name']});passed=bool(actual and actual[0]['researched'])
        else:
            actual=client.request('entity',c['entity']);passed=actual.get('status_name')==c['status']
        evidence.append({'check':c,'passed':passed,'actual':actual})
    return evidence


def run_order(order_id,objective,actions,checks,root=ROOT,seconds=35,client=None):
    if not isinstance(order_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',order_id):raise ValueError('Invalid order ID')
    if not isinstance(objective,str) or not 1<=len(objective)<=240:raise ValueError('Use a short public objective')
    if not 0<seconds<=40:raise ValueError('seconds must be >0 and <=40')
    validate(actions,checks)
    root=Path(root);client=client or Client(root);deadline=time.monotonic()+seconds
    spec={'objective':objective,'actions':actions,'checks':checks}
    with file_lock(root/'runtime/actor.guard'):
        hello=client.request('hello');path=root/'runtime/work-orders.json'
        db=json.loads(path.read_text()) if path.exists() else {'world':hello['world_id'],'orders':{}}
        if db['world']!=hello['world_id']:raise RuntimeError('Work-order world mismatch; preserve evidence and reconcile')
        active=[k for k,v in db['orders'].items() if v['status'] in ('active','waiting') and k!=order_id]
        if active:return {'status':'blocked','reason':'another_order_active','order_ids':active}
        row=db['orders'].get(order_id)
        if row and row['spec']!=spec:raise ValueError('Order ID reused with different intent')
        if not row:
            row={'spec':spec,'index':0,'status':'active','min_tick':hello['tick']};db['orders'][order_id]=row
        if hello['tick']<row['min_tick']:raise RuntimeError('World tick rolled back; do not replay stale work orders')
        if row['status'] in ('completed','blocked'):return row
        def save():write_json(path,db)
        save()
        client.request('announce',{'objective':objective,'action':'Executing verified work order '+order_id},order_id+'-status')
        while row['index']<len(actions) and time.monotonic()<deadline:
            index=row['index'];action=actions[index];identity=order_id+'-'+str(index)
            job=client.request('job')
            if job.get('status')=='running' and job.get('action_id')!=identity:
                row.update(status='waiting',reason='another_character_job');save();return row
            row.update(status='active',pending_id=identity);save()  # Persist before side effect.
            try:
                result=step(action['operation'],action['arguments'],identity,
                            timeout=max(0,min(30,deadline-time.monotonic())),client=client)
            except Exception as exc:
                # Outcome may have committed; retain exact ID/args for inspection, never invent a retry.
                row.update(status='blocked',reason=str(exc),recovery='Inspect action_status for pending_id and live state before creating a corrected order.');save();return row
            row['min_tick']=result['observation']['tick'];row['last_result']=result
            job=result.get('job')
            if (job and job.get('action_id')==identity and job['status']=='running') or result['craft_pending']:
                row.update(status='waiting',reason='job_or_queue_running');save();return row
            if (job and job.get('action_id')==identity and job['status'] in ('blocked','failed','cancelled')) or result['receipt'].get('partial'):
                row.update(status='blocked',reason='action_incomplete');save();return row
            row['index']+=1;row.pop('pending_id',None);save()
        if row['index']==len(actions):
            row['evidence']=verify(client,checks,client.request('observe'))
            row['status']='completed' if all(x['passed'] for x in row['evidence']) else 'blocked'
            row['reason']='postconditions_checked'
        else:row['status']='waiting'
        save();return row


def release_order(order_id,root=ROOT):
    """Abandon intent only after the character is idle; never rewrites receipts."""
    root=Path(root)
    with file_lock(root/'runtime/actor.guard'):
        c=Client(root);hello=c.request('hello')
        if c.request('job').get('status')=='running':raise RuntimeError('Cancel/reconcile the character job first')
        path=root/'runtime/work-orders.json';db=json.loads(path.read_text())
        if db['world']!=hello['world_id']:raise RuntimeError('World mismatch')
        db['orders'][order_id]['status']='blocked';db['orders'][order_id]['reason']='explicitly_abandoned'
        write_json(path,db);return {'order_id':order_id,'status':'abandoned','reason':'explicitly_abandoned'}


def resume_order(order_id,root=ROOT):
    """Load persisted immutable intent; run_order revalidates identity under the lock."""
    path=Path(root)/'runtime/work-orders.json'
    db=json.loads(path.read_text());row=db['orders'][order_id];spec=row['spec']
    return run_order(order_id,spec['objective'],spec['actions'],spec['checks'],root=root)


def order_summary(root,world):
    path=Path(root)/'runtime/work-orders.json'
    if not path.exists():return []
    db=json.loads(path.read_text())
    if db['world']!=world:return {'error':'Work-order world mismatch; reconcile before execution'}
    return [{'order_id':key,'objective':row['spec']['objective'],
             **{k:row[k] for k in ('status','index','pending_id','reason') if k in row}}
            for key,row in list(db['orders'].items())[-16:]]


def compact_order(row):
    """Model-facing handoff; complete intent/results remain in work-orders.json."""
    result={k:row[k] for k in ('status','reason','recovery','index','pending_id','min_tick','order_ids') if k in row}
    spec=row.get('spec',{})
    if spec:result.update(objective=spec['objective'],actions_total=len(spec['actions']))
    last=row.get('last_result')
    if last:
        observation=last['observation'];character=observation.get('character',{})
        result['live_result']={'tick':observation['tick'],'position':character.get('position'),
            'inventory':character.get('inventory'), 'job':last.get('job'),
            'craft_pending':last['craft_pending'],'receipt':last['receipt']}
    if 'evidence' in row:
        result['checks']=[{'check':e['check'],'passed':e['passed'],
            'actual':e['actual'] if isinstance(e['actual'],(int,float,bool,str)) else 'See original receipt/live inspection'} for e in row['evidence']]
    result['note']='Persisted order result; resume by order ID. Full plan/history stays on disk. Reconcile live state after restart.'
    return result
