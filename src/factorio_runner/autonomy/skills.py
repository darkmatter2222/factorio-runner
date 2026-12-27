"""Compile bounded, inspectable skills. Never execute model-generated Python/Lua."""
import math
from ..client import ACTIONS

MUTATIONS=ACTIONS-{'announce','follow','unfollow','cancel','checkpoint','build'}
CATALOG={
 'navigate':'{position:{x,y}}: walk in bounded segments with limited detours',
 'explore':'{position:{x,y}}: visibly walk toward a frontier and chart terrain',
 'gather':'{resource,position:{x,y},count,item?}: approach, mine until inventory increases by count; at most 12 batches',
 'craft':'{recipe,count}: execute recipe count times and verify actual products',
 'run_batch':'{unit_number,recipe,count}: load a powered dedicated assembler for 1..20 cycles and leave it running',
 'supply':'{unit_number,inventory,item,count}: approach and insert exact quantity',
 'collect':'{unit_number,inventory,item,count}: approach and extract exact quantity',
 'smelt':'{unit_number,ore,product,count,fuel:"coal",fuel_count:5}: supply existing furnace, wait and collect count output',
 'build_cell':'{entities:[{item,position:{x,y},direction:0,recipe?,inputs:[{inventory,item,count}]}],checks:[...]}: construct and supply a layout; verify checks',
 'power_cell':'Same as build_cell; include offshore pump, boiler, steam engine, poles and a supplied working electric load. Live geometry and sustained steam/power/load checks are mandatory.',
 'science_cell':'Same as build_cell; checks must include production or technology. Layout/materials must be available.',
 'research':'{technology}: select science research and wait for actual unlock',
 'launch':'{unit_number}: approach silo, request launch and wait for new launch evidence',
 'work_order':'{actions:[{operation,arguments,bind?}],checks:[...]}: bounded custom sequence of guarded actions; use only documented bridge operations; construction must use build_cell with layout preflight',
}
CHECK_HELP='Checks: {kind:"inventory",item,minimum}; {kind:"production",item,delta}; {kind:"technology",name}; {kind:"entity_status",entity:{unit_number or ref},status}; {kind:"launches",delta}. {kind:"power_supply",generator:{unit_number or ref},consumer:{unit_number or ref}} verifies steam, working generator and working powered load on the same network. ref refers to build_cell names cell0,cell1 or bind from a work_order.'


def integer(n,lo=1,hi=10000):
    if isinstance(n,bool) or not isinstance(n,int) or not lo<=n<=hi:raise ValueError(f'Expected integer {lo}..{hi}')
    return n


def position(p):
    if not isinstance(p,dict) or set(p)!={'x','y'}:raise ValueError('position requires x and y')
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or abs(v)>999999 for v in p.values()):raise ValueError('Invalid position')
    return dict(p)


def check_schema(check):
    shapes={'factory_route':{'kind','cell'},'inventory':{'kind','item','minimum'},'production':{'kind','item','delta'},'technology':{'kind','name'},
            'entity_status':{'kind','entity','status'},'power_supply':{'kind','generator','consumer'},'launches':{'kind','delta'}}
    kind=check.get('kind')
    if kind not in shapes or set(check)!=shapes[kind]:raise ValueError('Invalid check; '+CHECK_HELP)
    if kind=='inventory':integer(check['minimum'])
    if kind in ('production','launches'):integer(check['delta'])


def compile_skill(name,args):
    if name not in CATALOG or not isinstance(args,dict):raise ValueError('Unknown skill or invalid arguments')
    fields={
        'navigate':({'position'},set()),'explore':({'position'},set()),
        'gather':({'resource','position','count'},{'item'}),'craft':({'recipe','count'},set()),
        'supply':({'unit_number','inventory','item','count'},set()),'collect':({'unit_number','inventory','item','count'},set()),
        'run_batch':({'unit_number','recipe','count'},set()),
        'smelt':({'unit_number','ore','product','count'},{'fuel','fuel_count'}),
        'launch':({'unit_number'},set()),'research':({'technology'},set()),
        'work_order':({'actions','checks'},set()),'build_cell':({'entities','checks'},set()),
        'power_cell':({'entities','checks'},set()),'science_cell':({'entities','checks'},set())}
    required,optional=fields[name]
    if not required<=set(args) or set(args)-required-optional:raise ValueError('Invalid '+name+' fields; expected '+str(sorted(required))+', optional '+str(sorted(optional)))
    nodes=[];checks=[]
    def node(kind,**kw):nodes.append({'kind':kind,**kw})
    def action(op,a,bind=None):node('action',operation=op,arguments=a,**({'bind':bind} if bind else {}))
    def approach(ref):node('approach',entity=ref)
    def transfer(ref,inventory,item,count,direction):
        action('transfer',{**ref,'inventory':inventory,'item':item,'count':integer(count),'direction':direction})
    if name in ('navigate','explore'):
        if set(args)!={'position'}:raise ValueError('Expected position only')
        node('navigate',position=position(args['position']))
    elif name=='gather':
        if set(args)-{'resource','position','count','item'} or not {'resource','position','count'}<=set(args):raise ValueError('Expected resource, position and count')
        target=position(args['position']);approach({'name':args['resource'],'position':target})
        node('gather',resource=args['resource'],item=args.get('item',args['resource']),position=target,count=integer(args['count'],1,500))
    elif name=='craft':
        if set(args)!={'recipe','count'}:raise ValueError('Expected recipe and count')
        node('craft',recipe=args['recipe'],count=integer(args['count'],1,1000))
    elif name=='run_batch':
        integer(args['count'],1,20)
        approach({'unit_number':integer(args['unit_number'],1,1000000000)})
        # Controller.submit adds exactly the missing inputs from live recipe data.
    elif name in ('supply','collect','smelt','launch'):
        ref={'unit_number':integer(args['unit_number'],1,1000000000)};approach(ref)
        if name in ('supply','collect'):
            transfer(ref,args['inventory'],args['item'],args['count'],'insert' if name=='supply' else 'extract')
        elif name=='launch':action('launch',ref);checks=[{'kind':'launches','delta':1}]
        else:
            node('smelt',entity=ref,ore=args['ore'],product=args['product'],count=integer(args['count'],1,50),
                 fuel=args.get('fuel','coal'),fuel_count=integer(args.get('fuel_count',5),1,100))
    elif name=='research':
        action('research',{'technology':args['technology']});checks=[{'kind':'technology','name':args['technology']}]
    elif name in ('build_cell','power_cell','science_cell'):
        entities=args['entities']
        if not isinstance(entities,list) or not 1<=len(entities)<=24:raise ValueError('A cell needs 1..24 entities')
        for i,e in enumerate(entities):
            if not {'item','position'}<=set(e) or set(e)-{'item','position','direction','recipe','inputs'}:raise ValueError('Invalid cell entity fields')
            at=position(e['position']);node('navigate',position={'x':at['x']+2,'y':at['y']+2})
            action('build',{'item':e['item'],'position':at,'direction':integer(e.get('direction',0),0,15)},'cell'+str(i))
            ref={'ref':'cell'+str(i)};approach(ref)
            if e.get('recipe'):action('set_recipe',{**ref,'recipe':e['recipe']})
            for entry in e.get('inputs',[]):
                if set(entry)!={'inventory','item','count'}:raise ValueError('Invalid machine input fields')
                transfer(ref,entry['inventory'],entry['item'],entry['count'],'insert')
        checks=list(args['checks'])
        if name=='power_cell':
            generators=[i for i,e in enumerate(entities) if e['item']=='steam-engine']
            if not generators or not any(e['item']=='boiler' for e in entities):raise ValueError('A steam power cell must include a boiler and steam engine')
            checks += [{'kind':'entity_status','entity':{'ref':'cell'+str(i)},'status':'working'} for i in generators]
        required='entity_status' if name=='power_cell' else 'production'
        if name!='build_cell' and not any(c.get('kind') in ({required,'technology'} if name=='science_cell' else {required}) for c in checks):
            raise ValueError('Production cell needs an operational completion check')
    else:
        actions=args['actions']
        if not isinstance(actions,list) or not 1<=len(actions)<=64:raise ValueError('Expected 1..64 actions')
        for a in actions:
            if not {'operation','arguments'}<=set(a) or set(a)-{'operation','arguments','bind'}:raise ValueError('Invalid action fields')
            if a['operation'] not in MUTATIONS or not isinstance(a['arguments'],dict):raise ValueError('Unsupported work-order action')
            action(a['operation'],a['arguments'],a.get('bind'))
        checks=args['checks']
    if not isinstance(checks,list) or len(checks)>16:raise ValueError('At most 16 checks')
    if name in ('work_order','build_cell','power_cell','science_cell') and not checks:raise ValueError('Measurable completion checks required')
    for c in checks:check_schema(c)
    if len(nodes)>128:raise ValueError('Skill exceeds 128 nodes; split into smaller objectives')
    return {'name':name,'arguments':args,'nodes':nodes,'checks':checks}
