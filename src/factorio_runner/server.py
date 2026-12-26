"""MCP is a tool interface; MasterGoal remains the only continuation scheduler."""
import json
import time
from pathlib import Path
from .config import ROOT, load
from .client import Client, READS, ACTIONS
from .lifecycle import start
from .memory import Memory
from .planning import production, layout, map_svg


def serve():
    from mcp.server.fastmcp import FastMCP
    class StrictGameMCP(FastMCP):
        async def list_tools(self):
            entries=await super().list_tools()
            for tool in entries:tool.inputSchema['additionalProperties']=False
            return entries

        async def call_tool(self,name,arguments):
            entries=await self.list_tools()
            entry=next((t for t in entries if t.name==name),None)
            if entry:
                unknown=set(arguments)-set(entry.inputSchema.get('properties',{}))
                if unknown:raise ValueError('Unknown '+name+' argument(s): '+', '.join(sorted(unknown)))
            return await super().call_tool(name,arguments)

    mcp=StrictGameMCP('factorio-runner')

    @mcp.tool()
    def ensure_world_running(open_steam: bool = True) -> dict:
        """First step of goal.md: discover Steam Factorio, initialize once, start/resume isolated world, attach verified bridge, optionally launch Steam viewer. No save reset. May take 120 seconds. On failure inspect runtime/server.log; never fabricate success."""
        return start(ROOT,watch=open_steam)

    @mcp.tool()
    def game_brief() -> dict:
        """Preferred resumption read: version-checked live state, machine blockers, stall advisory and compact work-order/deferred-issue memory. Never treats saved intent as completion evidence."""
        from .briefing import briefing
        return briefing()

    @mcp.tool()
    def game_read(operation: str = 'observe', arguments: dict | None = None) -> dict:
        """Read live game: hello, observe, scan, inspect, recipes, technology, job, modules, evidence, action_status, placement, resources, viewers. Read the Factorio skill for argument shapes. Results are authoritative only at their returned tick."""
        if operation not in READS:raise ValueError('Read operation required')
        return {'data':Client().request(operation,arguments)}

    @mcp.tool()
    def game_action(operation: str, arguments: dict, action_id: str) -> dict:
        """Guarded action: walk, mine, craft, build, transfer, set_recipe, research, rotate, launch, cancel, register_module, checkpoint, pickup, follow, unfollow. Stable unique action_id required. On timeout inspect action_status and retry only identical ID/arguments. Poll job after walk/mine; never assume submitted means complete."""
        if operation not in ACTIONS:raise ValueError('Action operation required')
        return {'data':Client().request(operation,arguments,action_id)}

    @mcp.tool()
    def game_step(operation: str, arguments: dict, action_id: str) -> dict:
        """Preferred gameplay action. Submit once, wait up to 40 seconds for walk/mine/craft, return receipt, job and observation together. Running after timeout means keep polling, never resubmit under a new ID. Check craft_pending and partial: a queued craft is not a completed batch."""
        from .steps import step
        return step(operation, arguments, action_id)

    @mcp.tool()
    def wait_and_observe(seconds: float = 2) -> dict:
        """Let the actual simulation advance, then observe. Does not fast-forward or manufacture resources. Bounded to 10 seconds."""
        if not 0<=seconds<=10:raise ValueError('seconds must be 0..10')
        time.sleep(seconds)
        return Client().request('observe')

    @mcp.tool()
    def remember(key: str, value: dict) -> dict:
        """Persist current objective, plan, action IDs, measurements and recovery notes across compaction. Intent only; not completion evidence."""
        c=Client();h=c.request('hello');return Memory(ROOT).put(h['world_id'],key,value)

    @mcp.tool()
    def recall() -> dict:
        """Recall intent for this verified live world; reconcile every plan with observe before continuing."""
        h=Client().request('hello');return Memory(ROOT).get(h['world_id'])

    @mcp.tool()
    def calculate_production(recipe: str, product: str, rate_per_second: float, crafting_speed: float = 1) -> dict:
        """Calculate machine/input requirements from live recipe data. Does not choose fluid processes, modules, or byproduct handling."""
        recipes=Client().request('recipes',{'name':recipe})
        if len(recipes)!=1:raise ValueError('Recipe not found')
        return production(recipes[0],rate_per_second,product,crafting_speed)

    @mcp.tool()
    def plan_template(template: str, x: float, y: float, rotation: int = 0) -> dict:
        """Generate a proposed layout/bill of materials. Template names: furnace_cell, assembler_cell. Must survey and validate placements; templates are not proof of working production."""
        if template not in {'furnace_cell','assembler_cell'}:raise ValueError('Unknown template')
        return layout(json.loads((ROOT/'templates'/f'{template}.json').read_text()),x,y,rotation)

    @mcp.tool()
    def render_map(radius: int = 32) -> dict:
        """Write an SVG schematic around the character, with entity centers and registered module bounds. Structured scan is authoritative. Unknown terrain remains unknown. Not a screenshot."""
        if not 1<=radius<=64:raise ValueError('Radius must be 1..64')
        c=Client();obs=c.request('observe');center=obs['character']['position']
        scan=c.request('scan',{'center':center,'radius':radius,'limit':500,'tiles':True})
        path=ROOT/'runtime/map.svg';path.write_text(map_svg(scan,obs,center,radius))
        return {'path':str(path),'tick':scan['tick'],'truncated':scan.get('next_offset') is not None,
                'note':'Entity centers only; request paginated scans for full detail.'}

    from .player_tools import register
    register(mcp)
    mcp.run(transport='stdio')
