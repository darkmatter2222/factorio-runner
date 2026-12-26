"""Configure gameplay independently of optional host-plugin installation."""
import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def parse_jsonc(source):
    # Keep offsets stable so edits preserve unrelated formatting/comments.
    pattern=r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/'
    clean=re.sub(pattern,lambda m: re.sub(r'[^\r\n]',' ',m[0]) if m[0].startswith(('//','/*')) else m[0],source)
    clean=re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',lambda m:' ' if m[0]==',' else m[0],clean)
    data=json.loads(clean)
    if not isinstance(data,dict):raise ValueError('OpenCode config must be an object')
    return data,clean


def root_values(clean):
    decoder=json.JSONDecoder();i=clean.index('{')+1;spans={}
    while True:
        while clean[i].isspace() or clean[i]==',':i+=1
        if clean[i]=='}':return spans,i
        key,end=decoder.raw_decode(clean,i);i=end
        while clean[i].isspace():i+=1
        if clean[i]!=':':raise ValueError('Expected config property separator')
        i+=1
        while clean[i].isspace():i+=1
        start=i;_,i=decoder.raw_decode(clean,i);spans[key]=(start,i)


def configure(root,python):
    root=Path(root).resolve()
    config=root/('opencode.jsonc' if (root/'opencode.jsonc').exists() else 'opencode.json')
    source=config.read_text(encoding='utf-8-sig') if config.exists() else '{}'
    data,clean=parse_jsonc(source);spans,closing=root_values(clean)
    mcp=data.get('mcp',{})
    if not isinstance(mcp,dict):raise ValueError('mcp must be an object; original config preserved')
    mcp.pop('factorio',None)
    servers=mcp.setdefault('servers',{})
    if not isinstance(servers,dict):raise ValueError('mcp.servers must be an object; original config preserved')
    servers['factorio']={'type':'local','command':[python,str(root/'runner.py'),'mcp'],
        'cwd':str(root),'codemode':False,'protocol':'legacy','timeout':{'startup':30000,'execution':180000}}
    updates={'mcp':mcp,'default_agent':'factorio'};edits=[];missing=[]
    for key,value in updates.items():
        text=json.dumps(value,indent=2)
        if key in spans:edits.append((*spans[key],text))
        else:missing.append(json.dumps(key)+': '+text)
    if missing:
        # Insert before closing brace; JSONC trailing commas may already supply the separator.
        suffix=source[max((end for _,end in spans.values()),default=closing):closing]
        suffix=re.sub(r'//[^\r\n]*|/\*[\s\S]*?\*/','',suffix)
        comma=',' if spans and ',' not in suffix else ''
        edits.append((closing,closing,comma+'\n'+',\n'.join(missing)+'\n'))
    for start,end,text in sorted(edits,reverse=True):source=source[:start]+text+source[end:]
    parse_jsonc(source)  # Validate complete edited document before writing anything.
    if config.exists():shutil.copyfile(config,str(config)+'.factorio-backup')
    config.write_text(source+'\n',encoding='utf-8')
    return config


async def check_mcp(root):
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    async with stdio_client(StdioServerParameters(command=sys.executable,args=[str(Path(root)/'runner.py'),'mcp'],cwd=str(root))) as (reader,writer):
        async with ClientSession(reader,writer) as session:
            await session.initialize();listing=await session.list_tools()
            names={tool.name for tool in listing.tools}
            required={'ensure_world_running','game_brief','game_execute_order','game_resume_order'}
            if not required<=names:raise RuntimeError('MCP missing required game tools: '+', '.join(sorted(required-names)))
            return len(names)


def setup(root):
    root=Path(root).resolve()
    # Verify the exact Python executable that OpenCode will start, without running the game.
    async def probe():return await asyncio.wait_for(check_mcp(root),30)
    count=asyncio.run(probe())
    config=configure(root,sys.executable)
    result={'configured':str(config),'mcp_tools_verified':count,'plugin_dependencies':'pending'}
    npm=shutil.which('npm')
    if npm:
        try:
            node=shutil.which('node')
            npm_cli=Path(npm).parent/'node_modules/npm/bin/npm-cli.js'
            command=[node,str(npm_cli)] if node and npm_cli.exists() else [npm]
            subprocess.run([*command,'ci','--ignore-scripts','--no-audit','--no-fund'],
                           cwd=root/'.opencode/plugins/factorio-player',check=True,stdout=sys.stderr,timeout=180)
            result['plugin_dependencies']='installed'
        except (OSError,subprocess.SubprocessError) as exc:
            result['plugin_dependencies']='installation_failed'
            result['warning']='Game MCP is configured and verified; optional supervisor dependency installation failed: '+str(exc)
    else:
        result['plugin_dependencies']='npm_unavailable'
        result['warning']='Game MCP is configured and verified. npm is needed to install the supervisor dependencies.'
    result['next']='Run opencode mcp list here and confirm factorio is connected; restart OpenCode, then /goal forever goal.md. No Factorio server restart is needed for this setup fix.'
    return result
