"""Small OpenAI-compatible client. Stores decisions/usage, never hidden reasoning."""
import json
import copy
import os
import time
import uuid
from .diagnostics import safe_endpoint
import urllib.request
import urllib.error
from .skills import CATALOG,CHECK_HELP

DECISION={'type':'function','function':{'name':'decide','description':'Submit one game decision; public_status is a brief public action summary, never private reasoning.',
 'parameters':{'type':'object','properties':{'kind':{'type':'string','enum':['skill','inspect','note']},'public_status':{'type':'string'},
 'name':{'type':'string'},'arguments':{'type':'object'}},'required':['kind','public_status','name','arguments'],'additionalProperties':False}}}
SYSTEM='''You are Qwen, the Factorio player. Use only the decide function. A deterministic runtime executes skills while you plan.
Choose useful progress toward the user's objective. The factory state is external memory; do not repeat history or output reasoning.
Live state overrides notes. Only skill completion evidence proves success. No raw code, teleporting, item/research grants, speed changes or save resets.
Use existing machines before building replacements. Resolve exact recipe names via product queries; a guessed name failing is not a technology lock.
Use factory_cells for dedicated production. Never handcraft machine_products. Fix blocked fuel, power or access before duplicating equipment.
Prefer reusable skills and multi-action work orders. Check costs and reserve materials for the current objective. Avoid stockpiling unrelated ore.
While a skill is active you may inspect to prepare its successor, but a proposed next skill must wait for completion and fresh validation.
If last_query contains model_error.validation_errors, correct those exact schema errors on your next call. Do not repeat the invalid shape.
Known defects/rejected plans must not be retried unchanged. Respond with one concise public_status and one decision.
Use exactly the decide function with four top-level fields: kind, name, arguments, public_status. Put every action parameter inside arguments.
planning.crafting.direct_crafts lists recipe names and maximum craft counts from observed direct inputs. missing_for_one gives deficits.
Never propose locked_by_trigger recipes, or supply items missing from current inventory. Prefer the offered preparation step while waiting for credit.
Inspect resources with {name,radius?,center?}. Only gather uses {resource,position,count}. Use live nearest tile positions verbatim.
Inspect names: campaign (remaining science, production routes and silo budget), observe, resources, recipes, technology, scan, entity, spatial, modules, evidence, material_plan, build_sites, technology_frontier, playbook, layout, placement.
Do not restart planning on each request. inspection_memory contains prior results and loaded_playbooks.
Read whole_game only when it is absent from loaded_playbooks. Current character inventory/position are already supplied; observe is usually redundant.
planning.prerequisite is derived from live technology, recipes and inventory. Prefer its exact step.
A completed craft with credited=false is an unresolved trigger. Only use the exact controller-supplied trigger craft if offered. Never retry it independently.
When blocker is present, resolve its missing prerequisites before returning to the rocket technology overview.
Choose a smaller feasible batch or a supplied suggested skill; do not retry a rejected material plan unchanged.
technology_frontier {target:"rocket-silo"} computes unfinished prerequisites from the live game; trigger research must be performed, not queued.
For steam installation copy the exact power_cell arguments including checks and fuel. Never build via work_order.
steam_plant.status awaiting_load means the equipment exists. Supply its lab and verify active research before claiming power.
Before using work_order, read playbook {name:"tool_contracts"} for exact operation arguments.
playbook names: tool_contracts, index, whole_game, production, research_power, logistics, oil, rocket, recovery.
For spatial/scan keep output bounded. note stores a short durable fact in arguments. Never claim a rocket without launch evidence.
'''


EXAMPLE={'kind':'inspect','name':'observe','arguments':{},'public_status':'Checking the factory'}
FIELDS={'kind','public_status','name','arguments'}


class DecisionError(ValueError):
    def __init__(self,issues,diagnostic):
        self.diagnostic={**diagnostic,'validation_errors':issues,'expected_example':EXAMPLE}
        super().__init__('; '.join(issues))


def _decode_object(raw):
    # Some compatible backends serialize an argument object twice.
    def unique(pairs):
        values=dict(pairs)
        if len(values)!=len(pairs):raise ValueError('Duplicate key')
        return values
    for _ in range(2):
        if not isinstance(raw,str):break
        raw=json.loads(raw,object_pairs_hook=unique)
    return raw


def validate_decision(result):
    """Log schema structure only. Never retain raw response/content/reasoning fields."""
    diagnostic={'response_type':type(result).__name__};normalizations=[]
    def fail(message):raise DecisionError([message],diagnostic)
    if not isinstance(result,dict):fail('Response must be a JSON object')
    choices=result.get('choices')
    if not isinstance(choices,list) or len(choices)!=1:fail('Response must contain exactly one choice')
    choice=choices[0]
    if not isinstance(choice,dict):fail('choices[0] must be an object')
    finish=choice.get('finish_reason');diagnostic['finish_reason']=finish if finish in ('tool_calls','stop','length','content_filter',None) else 'other'
    if finish=='length':fail('Model output truncated; no action accepted')
    message=choice.get('message')
    if not isinstance(message,dict):fail('choices[0].message must be an object')
    calls=message.get('tool_calls')
    diagnostic['tool_calls_type']=type(calls).__name__
    if not isinstance(calls,list) or len(calls)!=1:fail('Model must return exactly one decide tool call')
    function=calls[0].get('function') if isinstance(calls[0],dict) else None
    if not isinstance(function,dict) or function.get('name')!='decide':fail('Tool function must be named decide')
    raw=function.get('arguments');diagnostic['tool_arguments_type']=type(raw).__name__
    if isinstance(raw,str):
        try:decision=_decode_object(raw)
        except (ValueError,TypeError):fail('decide arguments must contain valid JSON (raw text omitted)')
    elif isinstance(raw,dict):decision=dict(raw);normalizations.append('backend supplied object tool arguments')
    else:fail('decide arguments must be a JSON object or JSON object string')
    diagnostic['decision_type']=type(decision).__name__
    if not isinstance(decision,dict):fail('Decoded decide arguments must be an object')
    extras=set(decision)-FIELDS
    if extras and extras <= {'reasoning','reasoning_content','explanation','comment','basis','confidence'} and all(
            isinstance(decision[key],(str,int,float)) for key in extras):
        decision={k:v for k,v in decision.items() if k in FIELDS}
        normalizations.append('removed non-action metadata')
    diagnostic['field_types']={k:type(decision[k]).__name__ for k in sorted(FIELDS) if k in decision}
    diagnostic['missing_fields']=sorted(FIELDS-set(decision))
    diagnostic['unexpected_field_count']=len(set(decision)-FIELDS)
    # These changes alter presentation/transport only; never infer an action or its kind.
    if 'public_status' not in decision:decision['public_status']='';normalizations.append('missing optional public_status defaulted to empty')
    if isinstance(decision.get('arguments'),str):
        try:args=_decode_object(decision['arguments'])
        except ValueError:args=None
        if isinstance(args,dict):decision['arguments']=args;normalizations.append('decoded JSON-string arguments object')
    issues=[]
    missing=FIELDS-set(decision)
    if missing:issues.append('Missing required fields: '+', '.join(sorted(missing)))
    if set(decision)-FIELDS:issues.append('Unexpected top-level fields: '+str(len(set(decision)-FIELDS))+'; only kind, name, arguments and public_status are permitted')
    if not isinstance(decision.get('kind'),str) or decision['kind'] not in ('skill','inspect','note'):issues.append('kind must be skill, inspect or note')
    if not isinstance(decision.get('name'),str) or not 1<=len(decision['name'])<=80:issues.append('name must be a string of 1..80 characters')
    if not isinstance(decision.get('arguments'),dict):issues.append('arguments must be an object, received '+type(decision.get('arguments')).__name__)
    status=decision.get('public_status')
    if not isinstance(status,str) or len(status.encode())>240:issues.append('public_status must be a string of at most 240 bytes')
    if issues:raise DecisionError(issues,diagnostic)
    return decision,normalizations


class Model:
    def __init__(self,base_url,model='qwen4-35b-a3b',api_key_env='FACTORIO_LLM_API_KEY',timeout=45,event_sink=None):
        self.base_url=base_url.rstrip('/');self.model=model;self.timeout=timeout;self.key=os.environ.get(api_key_env,'')
        self.event_sink=event_sink or (lambda event:None)
        if not self.base_url.startswith(('http://','https://')):raise ValueError('Model URL must use http or https')
    def http(self,path,payload=None):
        headers={'Content-Type':'application/json'}
        if self.key:headers['Authorization']='Bearer '+self.key
        req=urllib.request.Request(self.base_url+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        try:
            with urllib.request.urlopen(req,timeout=self.timeout) as response:
                raw=response.read(2_000_001)
                if len(raw)>2_000_000:raise ValueError('Model response exceeds limit')
                return json.loads(raw)
        except urllib.error.HTTPError as exc:raise RuntimeError(f'Model endpoint returned HTTP {exc.code}; response body omitted') from None
        except urllib.error.URLError:raise RuntimeError('Model endpoint connection failed; check endpoint reachability') from None
    def probe(self):
        ids=[m['id'] for m in self.http('/models').get('data',[])]
        if self.model not in ids:raise RuntimeError('Configured Qwen model not found; available models: '+', '.join(ids))
        return {'model':self.model,'endpoint':safe_endpoint(self.base_url)}
    def decide(self,goal,context):
        tool=copy.deepcopy(DECISION)
        require_skill=context.get('planning',{}).get('require_skill',False)
        if require_skill:
            fields=tool['function']['parameters']['properties']
            fields['kind']['enum']=['skill']
            fields['name']['enum']=sorted(CATALOG)
        instruction='\nExecution recovery mode: kind MUST be skill. Choose a grounded suggested skill or another verified executable skill, not inspect/note.' if require_skill else ''
        suggestions=context.get('planning',{}).get('suggested_skills',[])
        task=context.get('planning',{}).get('prerequisite') or {}
        if require_skill and task.get('reserve_inputs') and task.get('step'):
            step=task['step']
            fields['name']['enum']=[step['name']]
            suggestions=[step]
            instruction='\nScience inputs reserved. Copy the required skill name and arguments exactly. Write only the public status yourself.'
        example=EXAMPLE if not require_skill else None
        if require_skill and suggestions:
            example={'kind':'skill','name':suggestions[0]['name'],'arguments':suggestions[0]['arguments'],
                     'public_status':'Preparing the next prerequisite'}
        guidance=('Required decision example: '+json.dumps(example) if example else
                  'Select a skill with arguments supported by current evidence. Never invent coordinates or entity IDs.')
        payload={'model':self.model,'messages':[{'role':'system','content':SYSTEM+instruction+'\n'+guidance+'\nSkills: '+json.dumps(CATALOG)+'\n'+CHECK_HELP},
            {'role':'user','content':json.dumps({'goal':goal,'state':context},separators=(',',':'))}],
            'tools':[tool],'tool_choice':{'type':'function','function':{'name':'decide'}},'temperature':0.15,'max_tokens':2048,'stream':False}
        request_id=uuid.uuid4().hex[:12];began=time.monotonic()
        self.event_sink({'event':'model_request','request_id':request_id,'model':self.model,'endpoint':safe_endpoint(self.base_url),
                         'context_chars':len(payload['messages'][1]['content']),'max_output_tokens':2048,'timeout_seconds':self.timeout})
        try:
            result=self.http('/chat/completions',payload)
            decision,normalizations=validate_decision(result)
        except DecisionError as exc:
            if example:exc.diagnostic['expected_example']=example
            else:exc.diagnostic.pop('expected_example',None)
            exc.diagnostic.update(request_id=request_id,elapsed_ms=round((time.monotonic()-began)*1000))
            self.event_sink({'event':'model_invalid',**exc.diagnostic})
            raise
        except Exception as exc:
            self.event_sink({'event':'model_transport_error','request_id':request_id,'error_type':type(exc).__name__,
                             'elapsed_ms':round((time.monotonic()-began)*1000)})
            raise
        raw_usage=result.get('usage',{})
        usage={k:v for k,v in raw_usage.items() if k in ('prompt_tokens','completion_tokens','total_tokens') and isinstance(v,int) and not isinstance(v,bool)} if isinstance(raw_usage,dict) else {}
        self.event_sink({'event':'model_response','request_id':request_id,'elapsed_ms':round((time.monotonic()-began)*1000),
                         'kind':decision['kind'],'usage':usage,'normalizations':normalizations})
        return decision,usage
