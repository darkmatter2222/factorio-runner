"""Bounded factual working memory; live observations override cached inspections."""
import json
import hashlib

def bounded(value,limit=14000):
    """Bound the entire serialized value, preserving JSON and explicit truncation."""
    if limit < 64:raise ValueError('Context limit must be at least 64')
    def size(v):return len(json.dumps(v,ensure_ascii=True))
    if size(value)<=limit:return value
    if isinstance(value,dict):
        out={'_truncated':True}
        for key,item in value.items():
            room=limit-size(out)-size(str(key))-8
            if room<64:break
            candidate=item if size(item)<=room else bounded(item,room)
            if size({**out,key:candidate})<=limit:out[key]=candidate
        return out
    if isinstance(value,list):
        out={'items':[],'truncated':True,'total':len(value)}
        for item in value:
            if size({**out,'items':out['items']+[item]})>limit:break
            out['items'].append(item)
        return out
    # JSON escaping can expand Unicode/control characters by more than one byte.
    text=str(value)
    while size(text)>limit:text=text[:max(0,len(text)//2)]
    return text


def inspection_key(name,args):
    return hashlib.sha256(json.dumps([name,args],sort_keys=True).encode()).hexdigest()[:20]


def remember_inspection(state,name,args,result,tick):
    memory=state.setdefault('inspection_memory',{})
    key=inspection_key(name,args)
    memory.pop(key,None)
    memory[key]={'name':name,'arguments':args,'observed_tick':tick,'result':bounded(result,3500)}
    while len(memory)>6:memory.pop(next(iter(memory)))
    if name=='playbook':
        state.setdefault('loaded_playbooks',{})[args['name']]={'observed_tick':tick,'summary':result['text'][:600]}
    return key


def memory_context(state):
    return {'loaded_playbooks':state.get('loaded_playbooks',{}),
            'recent_inspections':list(reversed(list(state.get('inspection_memory',{}).values())[-4:])),
            'authority':'These are past observations, not current inventory. Do not reload whole_game or observe just to restart planning; current character state is already supplied.'}
