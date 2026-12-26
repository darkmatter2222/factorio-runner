"""Small OpenAI-compatible client. Stores decisions/usage, never hidden reasoning."""
import json
import os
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
Prefer reusable skills and multi-action work orders. Check costs and reserve materials for the current objective. Avoid stockpiling unrelated ore.
While a skill is active you may inspect to prepare its successor, but a proposed next skill must wait for completion and fresh validation.
Known defects/rejected plans must not be retried unchanged. Respond with one concise public_status and one decision.
Inspect names: observe, resources, recipes, technology, scan, entity, spatial, modules, evidence, material_plan, build_sites, technology_frontier, playbook, layout, placement.
Load playbook {name:"whole_game"} once and the relevant subject as needed; persist only short useful facts.
technology_frontier {target:"rocket-silo"} computes unfinished prerequisites from the live game; trigger research must be performed, not queued.
Before using work_order, read playbook {name:"tool_contracts"} for exact operation arguments.
playbook names: tool_contracts, index, whole_game, production, research_power, logistics, oil, rocket, recovery.
For spatial/scan keep output bounded. note stores a short durable fact in arguments. Never claim a rocket without launch evidence.
'''


class Model:
    def __init__(self,base_url,model='qwen4-35b-a3b',api_key_env='FACTORIO_LLM_API_KEY',timeout=45):
        self.base_url=base_url.rstrip('/');self.model=model;self.timeout=timeout;self.key=os.environ.get(api_key_env,'')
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
        except urllib.error.HTTPError as exc:raise RuntimeError(f'Model endpoint returned HTTP {exc.code}') from None
    def probe(self):
        ids=[m['id'] for m in self.http('/models').get('data',[])]
        if self.model not in ids:raise RuntimeError('Configured Qwen model not found; available models: '+', '.join(ids))
        return {'model':self.model,'endpoint':self.base_url}
    def decide(self,goal,context):
        payload={'model':self.model,'messages':[{'role':'system','content':SYSTEM+'\nSkills: '+json.dumps(CATALOG)+'\n'+CHECK_HELP},
            {'role':'user','content':json.dumps({'goal':goal,'state':context},separators=(',',':'))}],
            'tools':[DECISION],'tool_choice':{'type':'function','function':{'name':'decide'}},'temperature':0.15,'max_tokens':2048,'stream':False}
        result=self.http('/chat/completions',payload)
        choice=result['choices'][0]
        if choice.get('finish_reason')=='length':raise ValueError('Model output truncated; no action accepted')
        calls=choice['message'].get('tool_calls',[])
        if len(calls)!=1 or calls[0]['function']['name']!='decide':raise ValueError('Model must return exactly one decide tool call')
        decision=json.loads(calls[0]['function']['arguments'])
        if set(decision)!={'kind','public_status','name','arguments'} or decision['kind'] not in ('skill','inspect','note') or not isinstance(decision['arguments'],dict):raise ValueError('Invalid decision shape')
        if not isinstance(decision['name'],str) or not 1<=len(decision['name'])<=80:raise ValueError('Decision name must be 1..80 characters')
        status=decision['public_status']
        if not isinstance(status,str) or len(status.encode())>240:raise ValueError('Public status must be <=240 bytes')
        return decision,result.get('usage',{})
