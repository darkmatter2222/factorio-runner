"""One persistent game loop and one asynchronous Qwen request at a time."""
import json
import os
import queue
import threading
import time
import uuid
from pathlib import Path
from ..config import ROOT,write_json
from ..locking import file_lock
from ..client import Client
from ..lifecycle import start
from ..sessions import fresh_logs
from .controller import Controller
from .campaign import OutputMeter
from .preflight import inspection_args
from .prerequisites import failed, next_step
from .model import Model,DecisionError
from .diagnostics import RunLog,safe_endpoint

DEFAULTS={'base_url':'http://databrick:8110/v1','model':'qwen4-35b-a3b',
          'api_key_env':'FACTORIO_LLM_API_KEY','model_timeout':45,'tick_seconds':0.5}


from .working_memory import bounded,inspection_key


class PlannerWorker:
    def __init__(self,model):self.model=model;self.results=queue.Queue();self.busy=False;self.started=0
    def request(self,goal,context,token):
        if self.busy:raise RuntimeError('Model request already in flight')
        self.busy=True;self.started=time.monotonic()
        def work():
            try:self.results.put((token,self.model.decide(goal,context),None))
            except Exception as exc:
                detail={'error_type':type(exc).__name__,'message':str(exc)[:1000]}
                if isinstance(exc,DecisionError):detail.update(exc.diagnostic)
                self.results.put((token,None,detail))
        threading.Thread(target=work,daemon=True,name='qwen-planner').start()
    def poll(self):
        try:result=self.results.get_nowait();self.busy=False;return result
        except queue.Empty:return None


def load_settings(root,args):
    path=Path(root)/'agent.local.json';settings={**DEFAULTS,**(json.loads(path.read_text()) if path.exists() else {})}
    if os.environ.get('FACTORIO_LLM_URL'):settings['base_url']=os.environ['FACTORIO_LLM_URL']
    for key in ('base_url','model'):
        if getattr(args,key,None):settings[key]=getattr(args,key)
    if not .1<=settings['tick_seconds']<=5:raise ValueError('tick_seconds must be 0.1..5')
    return settings


def send_control(command,root=ROOT):
    root=Path(root);path=root/'runtime/controller-state.json'
    if not path.exists():raise RuntimeError('No standalone controller state yet')
    state=json.loads(path.read_text())
    if command=='status':
        active=state.get('active')
        return {'run_id':state.get('run_id'),'heartbeat':state.get('heartbeat'),'paused':state['paused'],
                'pause_reason':state.get('pause_reason'),'heartbeat_age_seconds':round(time.time()-state.get('heartbeat',0),1),
                'control_ack':state.get('control_ack'),'active':{k:active[k] for k in ('id','name','objective','index','status')} if active else None,'events':state['events'][-4:]}
    if command not in ('pause','resume','stop','cancel'):raise ValueError('Unknown controller command')
    request={'id':uuid.uuid4().hex,'run_id':state.get('run_id'),'command':command}
    write_json(root/'runtime/controller-command.json',request)
    return {'queued':request,'note':'Check control status for acknowledgement; server/production are not killed.'}


def apply_control(controller,root):
    path=Path(root)/'runtime/controller-command.json'
    if not path.exists():return False
    request=json.loads(path.read_text());state=controller.state
    if request['id']==state.get('control_ack'):return False
    state['control_ack']=request['id']
    if request.get('run_id')!=state['run_id']:controller.save();return False
    command=request['command']
    if command in ('pause','stop','cancel'):controller.pause('User '+command)
    if command=='cancel' and state['active']:controller.finish('cancelled','User cancelled skill')
    if command=='resume':controller.resume()
    controller.event('control_ack',command=command,id=request['id']);controller.save()
    return command=='stop'


def loop(controller,model,goal,settings,root=ROOT,stop_event=None,max_cycles=None,run_id=None):
    root=Path(root);worker=PlannerWorker(model);last_query={};reads=0;errors=0;proposal=None;prefetched=None;cycles=0
    model_errors=0;retry_at=0;last_status=0;was_paused=controller.state['paused'];inspection_counts={};planning_stalls=0
    controller.state['run_id']=run_id or uuid.uuid4().hex;controller.save()
    assist='[rocket-prerequisites]' in goal.splitlines()
    def remaining_reads():
        budget=(1 if planning_stalls else 4) if assist else 8
        return max(0,budget-reads)
    task=None
    idle_decisions=0
    refresh_at=0;execution_only=False;overdue=False;reported_blocker=None
    meter=OutputMeter()
    last_trigger_warning=None
    while not (stop_event and stop_event.is_set()):
        began=time.monotonic()
        if apply_control(controller,root):break
        if was_paused and not controller.state['paused']:
            model_errors=0;errors=0;reads=0;retry_at=0;prefetched=None;inspection_counts={}
            execution_only=False;planning_stalls=0
        was_paused=controller.state['paused']
        controller.tick();controller.state['heartbeat']=time.time();controller.save();cycles+=1
        if not controller.state['paused']:
            metrics=meter.update(controller.observation)
            if metrics:
                controller.state['rates']=metrics
                controller.event('factory_rates',**metrics)
        else:
            meter=OutputMeter()
        warning=controller.observation.get('trigger_craft_warning')
        if warning!=last_trigger_warning:
            controller.event('trigger_craft_warning' if warning else 'trigger_probe_recovered',error=warning)
            last_trigger_warning=warning
        active=controller.state['active']
        if controller.state['paused']:
            proposal=None;task=None;idle_decisions=0
        ready=worker.poll()
        if ready:
            token,result,error=ready
            if controller.state['paused'] or overdue:
                controller.event('decision_discarded',reason='expired' if overdue else 'paused')
                overdue=False
            elif error:
                model_errors+=1;last_query={'model_error':error}
                # A malformed decision is never executed. A known prerequisite
                # can still be recomputed independently under the rocket goal.
                if assist and not active and not token.get('active') and error.get('validation_errors'):
                    idle_decisions+=1
                pause=model_errors>=3 and not assist and not active and not token.get('active')
                delay=min(30,2**min(model_errors,5))
                if assist and task and task.get('step') and error.get('validation_errors'):
                    # Never execute the malformed call. Recompute a bounded
                    # alternative immediately from authoritative game state.
                    idle_decisions=2
                    delay=0
                retry_at=time.monotonic()+delay
                controller.event('model_error',attempt=model_errors,error=error,
                                 retry_seconds=None if pause else delay,diagnostic_file='runtime/last-model-error.json')
                if pause:controller.pause('Three model failures. Read runtime/player.log and last-model-error.json, correct the reported issue, then run python runner.py control resume')
            else:
                model_errors=0
                if not active and not token.get('active'):
                    idle_decisions+=1
                decision,usage=result
                controller.event('model_decision',kind=decision['kind'],name=decision['name'],usage=usage)
                # A planned successor based on a failed/cancelled skill cannot start.
                source=token.get('active')
                prior=next((h for h in reversed(controller.state['history']) if h['id']==source),None)
                valid=not source or (active and active['id']==source) or (prior and prior['status']=='completed')
                if not valid:
                    last_query={'replan':'Previous skill failed or was cancelled; use current evidence'};proposal=None
                else:
                    try:
                        if token.get('require_skill') and decision['kind']!='skill':
                            raise ValueError('Recovery decision must select an executable skill from supplied evidence; repeated inspection is not progress')
                        if decision['kind']=='inspect':
                            reads+=1
                            decision['arguments']=inspection_args(decision['name'],decision['arguments'])
                            key=inspection_key(decision['name'],decision['arguments'])
                            inspection_counts[key]=inspection_counts.get(key,0)+1
                            if not active and inspection_counts[key]>2:
                                if assist:execution_only=True
                                raise ValueError('Repeated identical inspection: use retained evidence and choose a skill')
                            if reads>8:raise ValueError('Inspection budget exhausted: select a skill from known prerequisites or a specific blocker')
                            last_query={'inspection':decision['name'],'result':bounded(controller.inspect(decision['name'],decision['arguments'])),
                                'repeat_count':inspection_counts[key],'next':'Use retained inspection_memory and current character state. Resolve the blocker or choose a skill; do not restart the observation/playbook cycle.'}
                            controller.event('inspection_completed',name=decision['name'],repeat_count=inspection_counts[key],reads_remaining=remaining_reads())
                        elif decision['kind']=='note':
                            reads+=1
                            if reads>8:raise ValueError('No execution after eight decisions; select a grounded skill')
                            if len(json.dumps(decision['arguments']))>2000:raise ValueError('Keep notes under 2 KB')
                            if len(controller.state['notes'])>=12 and decision['name'] not in controller.state['notes']:
                                controller.state['notes'].pop(next(iter(controller.state['notes'])))
                            controller.state['notes'][decision['name']]=decision['arguments'];last_query={'note_saved':decision['name']}
                        else:
                            from .skills import compile_skill
                            compile_skill(decision['name'],decision['arguments'])
                            proposal=(decision,source)
                        if decision['public_status']:
                            controller.event('public_action',message=decision['public_status']);controller.public(decision['public_status'])
                    except Exception as exc:
                        last_query={'decision_rejected':str(exc)};errors+=1;controller.event('decision_rejected',error=str(exc))
                        if reads>9 or errors>=3:
                            task=None;planning_stalls+=1;delay=min(60,5*2**min(planning_stalls-1,4))
                            retry_at=time.monotonic()+delay;reads=0;errors=0;prefetched=None
                            controller.event('planning_retry',reason=str(exc),retry_seconds=delay,
                                next='Use retained query results and live task evidence; game observation continues')
        active=controller.state['active']
        if proposal and not active and not controller.state['paused']:
            decision,source=proposal;proposal=None
            prior=next((h for h in reversed(controller.state['history']) if h['id']==source),None)
            if source and (not prior or prior['status']!='completed'):
                last_query={'replan':'Successor invalidated by failed/cancelled skill'}
            else:
                try:
                    same=task and task.get('step')=={'name':decision['name'],'arguments':decision['arguments']}
                    if task and task.get('reserve_inputs') and not same:
                        raise ValueError('Reserve science materials. Use the verified prerequisite step.')
                    if task and task.get('mode')=='steam installation' and decision['name'] in ('power_cell','build_cell','science_cell') and not same:
                        raise ValueError('Use the exact surveyed steam step. A modified layout has no reserved work position.')
                    if task and task.get('mode')=='craft-item' and decision['name']=='craft':
                        if decision['arguments']['recipe']==task['target'] and not same:
                            raise ValueError('Finish the verified trigger prerequisites first and craft only the requested count')
                    controller.submit(decision['name'],decision['arguments'],decision['public_status'],
                                      prerequisite=task if same else None)
                    last_query={};prefetched=None;errors=0;reads=0;inspection_counts={};planning_stalls=0
                    execution_only=False;reported_blocker=None
                    idle_decisions=0;task=None
                except Exception as exc:last_query={'submission_rejected':str(exc)};errors+=1;controller.event('decision_rejected',error=str(exc))
                if errors>=3:
                    task=None
                    planning_stalls+=1;delay=min(60,5*2**min(planning_stalls-1,4))
                    retry_at=time.monotonic()+delay;errors=0;reads=0
                    controller.event('planning_retry',reason='Repeated skill submission rejection',retry_seconds=delay,
                        next='Replan from live prerequisites; rejected plans are not executed')
        active=controller.state['active']
        if not controller.state['paused'] and not worker.busy and not proposal and time.monotonic()>=retry_at:
            if assist and not active and (task is None or time.monotonic()>=refresh_at):
                refresh_at=time.monotonic()+15
                try:
                    task=next_step(controller)
                    if task.get('mode')=='factory' and task.get('step') and failed(controller,task['step']):
                        task={'mode':'factory diagnosis','reason':'Factory step failed twice. Check access or repair the affected machine.',
                              'blocked_step':task['step']}
                    controller.event('prerequisite_plan',**task)
                    reason=task.get('reason')
                    if reason and reason!=reported_blocker and reason!='Character is busy':
                        if task.get('waiting_for_credit'):
                            controller.event('research_held',reason=reason)
                            controller.public('Waiting for native research credit',blocker=reason)
                        else:
                            controller.public('Planning next step',blocker=reason)
                        reported_blocker=reason
                except (ValueError,KeyError,TypeError,RuntimeError,OSError,IndexError) as exc:
                    task={'reason':str(exc)[:300]}
                    controller.event('prerequisite_unavailable',**task)
            if not active and task and task.get('step') and (task.get('automatic') or idle_decisions>=2):
                # A fallback is a new controller proposal, never a replay of a failed action.
                try:
                    current=task if task.get('mode')=='factory' else next_step(controller)
                    step=current.get('step')
                    if step:
                        args=step['arguments']
                        item=next((args[k] for k in ('resource','product','recipe','item') if k in args),current['target'])
                        objective=f"{step['name'].capitalize()} {args.get('count',1)} {item} for {current['target']}"
                        if step['name']=='run_batch':objective=f"Load {item} assembler for {args['count']} cycles"
                        if current.get('cell'):objective='Build production for '+current['cell']
                        if current.get('survey'):objective='Exploring to '+current['target']
                        if current.get('bootstrap') and step['name']=='craft':
                            objective=f"Handcraft {args['count']} {item} to build {current['bootstrap']}"
                        if current['mode']=='shore survey':objective='Survey a charted pump site for steam power'
                        if current['mode']=='steam installation':objective='Build and fuel a verified shoreline steam layout'
                        if current['mode']=='lab science':
                            objective=('Monitoring active ' if current.get('automatic') else 'Supply and research ')+current['target']
                        if current['mode']=='power recovery':
                            objective=('Gathering coal for boiler ' if step['name']=='gather' else 'Refueling boiler ')+str(current['boiler'])+' for lab '+str(current['lab'])
                        controller.submit(step['name'],step['arguments'],objective,prerequisite=current)
                        controller.event('prerequisite_started',source='controller',**current)
                        last_query={};reads=0;errors=0;inspection_counts={};planning_stalls=0
                        active=controller.state['active'];prefetched=None
                        execution_only=False;reported_blocker=None
                except (ValueError,KeyError,TypeError,RuntimeError,OSError,IndexError) as exc:
                    last_query={'prerequisite_rejected':str(exc)[:400]}
                    controller.event('prerequisite_rejected',error=last_query['prerequisite_rejected'])
                idle_decisions=0;task=None
            # Preplan one successor while the current skill runs its final nodes.
            near_end=active and active['name']!='research' and not active.get('prerequisite') and len(active['nodes'])-active['index']<=2 and prefetched!=active['id']
            if not active and task and task.get('machine_wait'):
                retry_at=refresh_at=time.monotonic()+2
            elif not active and task and task.get('waiting_for_credit'):
                retry_at=refresh_at
            elif not active or near_end:
                context=bounded(controller.context(),22000);context['last_query']=last_query
                suggestions=(context.get('blocker') or {}).get('suggested_skills',[])
                if task and task.get('step'):
                    suggestions=[task['step'],*suggestions]
                require_skill=not active and bool(suggestions) and (reads>=4 or bool((context.get('blocker') or {}).get('ready_to_collect')))
                # After a failed execution round allow one *new* fact. The
                # duplicate ledger survives retries until a skill starts.
                if assist and not active and planning_stalls and not reads and not suggestions:
                    execution_only=False
                if assist and not active and not remaining_reads():execution_only=True
                if not active and (execution_only or (task and task.get('step'))):
                    require_skill=True
                context['planning']={'prerequisite':task,'reads_since_action':reads,'reads_remaining':0 if require_skill else remaining_reads(),
                    'require_skill':require_skill,'suggested_skills':suggestions,
                    'instruction':'Choose a skill supported by current evidence' if require_skill else 'Use cached knowledge; inspect only a specific missing fact'}
                if assist and not active and controller.craft_options:
                    context['planning']['crafting']=controller.craft_options
                worker.request(goal,context,{'active':active['id'] if active else None,'require_skill':require_skill})
                if active:prefetched=active['id']
        if worker.busy and time.monotonic()-worker.started>settings['model_timeout']+10 and not controller.state['paused']:
            if not overdue:
                overdue=True
                controller.event('model_timeout',reason='Late decision will be discarded. No parallel requests.')
            if not active and not assist:controller.pause('Model wall-time exceeded; request remains isolated, no automatic retry')
        if time.monotonic()-last_status>=10:
            active=controller.state['active'];char=controller.observation['character']
            controller.event('status',mode='paused' if controller.state['paused'] else 'executing' if active else 'planning' if worker.busy else 'waiting_for_credit' if task and task.get('waiting_for_credit') else 'retry_wait' if time.monotonic()<retry_at else 'idle',
                research=controller.observation.get('research'),research_progress=controller.observation.get('research_progress'),
                skill=active['name'] if active else None,node=active['index'] if active else None,
                total_nodes=len(active['nodes']) if active else None,position=char.get('position'),
                model_wait_seconds=round(time.monotonic()-worker.started,1) if worker.busy else None,pause_reason=controller.state.get('pause_reason'))
            last_status=time.monotonic()
        was_paused=controller.state['paused']
        if max_cycles and cycles>=max_cycles:break
        delay=max(0,settings['tick_seconds']-(time.monotonic()-began))
        if stop_event:stop_event.wait(delay)
        else:time.sleep(delay)
    return {'status':'stopped','world_id':controller.state['world_id']}


def run(args,root=ROOT,*,exit_on_error=False):
    root=Path(root)
    if getattr(args,'new_world',False) and (args.check or args.attach):
        raise ValueError('--new-world is incompatible with --attach and --check')
    with file_lock(root/'runtime/controller.guard'):
        if not args.check:
            fresh_logs(root)
        log=RunLog(root,json_console=getattr(args,'json_logs',False),
                   verbose=getattr(args,'verbose',False),no_color=getattr(args,'no_color',False))
        try:
            return _run(args,root,log)
        except Exception as exc:
            log.emit({'event':'fatal','error_type':type(exc).__name__,'error':str(exc)[:1000],
                      'next':'See runtime/player.log; no automatic save reset or game-process termination'})
            if exit_on_error:raise SystemExit(1) from None
            raise
        finally:log.close()


def _run(args,root,log):
    root=Path(root);settings=load_settings(root,args)
    log.emit({'event':'startup','model':settings['model'],'endpoint':safe_endpoint(settings['base_url']),
              'log_file':str(root/'runtime/player.log'),'json_log_file':str(root/'runtime/player.jsonl')})
    model=Model(settings['base_url'],settings['model'],settings['api_key_env'],settings['model_timeout'],event_sink=log.emit)
    log.emit({'event':'model_connecting'})
    probe=model.probe();log.emit({'event':'model_connected',**probe})
    if args.check:
        decision,usage=model.decide('Connection test only. Return a note named connection with arguments {"ok":true}. Do not request a skill.',{'connection_test':True})
        if decision['kind']!='note':raise RuntimeError('Model canary did not honor read-only test')
        return {**probe,'structured_decision':'passed','usage':usage}
    goal_path=Path(args.goal)
    if not goal_path.is_absolute():goal_path=root/goal_path
    goal=goal_path.read_text(encoding='utf-8')
    if not 1<=len(goal)<=8000:raise ValueError('Goal must be 1..8000 characters; keep procedures in skills')
    if not args.attach:
        log.emit({'event':'game_starting','watch':not args.no_watch})
        started=start(root,watch=not args.no_watch,controller=True,new_world=getattr(args,"new_world",False))
    else:
        started={'state':'attached'}
        log.emit({'event':'game_attaching'})
    if started.get('archive'):
        log.emit(dict(event='world_archived',path=started['archive']))
    client=Client(root,controller=True)
    run_id=uuid.uuid4().hex
    controller=Controller(client,root,log.emit,run_id=run_id)
    log.emit({'event':'game_ready','state':started['state'],'tick':controller.observation['tick'],
              'bridge_revision':started.get('hello',{}).get('bridge_revision'),
              'trigger_craft_available':controller.observation.get('trigger_craft_available')})
    log.emit({'event':'world_bound','world_id':controller.state['world_id'],'tick':controller.observation['tick'],
              'recovered_skill':(controller.state.get('active') or {}).get('name')})
    controller.resume()
    try:
        return loop(controller,model,goal,settings,root,run_id=run_id)
    except KeyboardInterrupt:
        return {'status':'stopped','reason':'Ctrl+C'}
    finally:
        try:controller.pause('Controller exiting')
        except Exception as exc:controller.event('stop_warning',error=str(exc))
        try:
            controller.checkpoint();controller.event('checkpoint_requested',note='Asynchronous; verify server log before shutdown')
        except Exception as exc:controller.event('checkpoint_failed',error=str(exc))
