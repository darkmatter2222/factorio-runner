"""Typed game-facing API; all character work shares one executor lock."""
import hashlib
from .client import Client
from .config import ROOT
from .locking import file_lock
from .steps import step
from .factory_plan import material_plan, inventory_counts
from .orders import run_order as _run_order, release_order, compact_order

def run_order(*args,**kwargs):
    return compact_order(_run_order(*args,**kwargs))


def register(mcp):
    def act(operation,args,action_id):
        with file_lock(ROOT/'runtime/actor.guard'):
            c=Client();c.request('hello')
            c.request('announce',{'action':operation.replace('_',' ')},'public-'+hashlib.sha256(action_id.encode()).hexdigest())
            return step(operation,args,action_id,client=c)

    @mcp.tool()
    def game_walk(x:float,y:float,action_id:str,max_ticks:int=3600)->dict:
        """Walk to a free position, max 128 tiles away. Returns job status and measured position."""
        return act('walk',{'position':{'x':x,'y':y},'max_ticks':max_ticks},action_id)

    @mcp.tool()
    def game_approach(unit_number:int,action_id:str,attempt:int=0)->dict:
        """Choose a free adjacent position and walk within interaction range. Increase attempt once for a different blocked route."""
        return act('approach',{'unit_number':unit_number,'attempt':attempt},action_id)

    @mcp.tool()
    def game_mine(name:str,x:float,y:float,action_id:str,ticks:int=1800)->dict:
        """Mine a natural resource/tree or owned unprotected entity. ticks (not max_ticks) is 1..1800. Measure actual inventory delta."""
        return act('mine',{'name':name,'position':{'x':x,'y':y},'ticks':ticks},action_id)

    @mcp.tool()
    def game_craft(recipe:str,count:int,action_id:str)->dict:
        """Craft count recipe executions; wait boundedly. Check partial and craft_pending before dependent work."""
        return act('craft',{'recipe':recipe,'count':count},action_id)

    @mcp.tool()
    def game_transfer(unit_number:int,inventory:str,item:str,count:int,action_id:str,extract:bool=False)->dict:
        """Supply or collect from a machine using the inventory NAME returned by inspection. Approach first if out of reach."""
        return act('transfer',{'unit_number':unit_number,'inventory':inventory,'item':item,'count':count,
                               'direction':'extract' if extract else 'insert'},action_id)

    @mcp.tool()
    def game_build(item:str,x:float,y:float,action_id:str,direction:int=0)->dict:
        """Build one inventory item at a preflighted site; returns committed receipt and actual position. Directions N0 E4 S8 W12."""
        return act('build',{'item':item,'position':{'x':x,'y':y},'direction':direction},action_id)

    @mcp.tool()
    def game_public_status(objective:str,action:str,blocker:str='',outcome:str='',chat:bool=True)->dict:
        """Publish concise public gameplay status to the spectator HUD/chat. Do not send hidden reasoning, chain of thought, or private scratchpads."""
        import uuid
        return Client().request('announce',{'objective':objective,'action':action,'blocker':blocker,
                                           'outcome':outcome,'chat':chat},'public-'+uuid.uuid4().hex)

    @mcp.tool()
    def game_material_plan(item:str,count:int,reservations:dict|None=None)->dict:
        """Live recipe dependency plan, material shortages, unlocks and reserved inventory. No actions; does not assume handcrafting can run machine recipes."""
        c=Client();obs=c.request('observe')
        return material_plan(item,count,c.request('recipes'),obs['character']['inventory'],c.request('technology'),reservations)

    @mcp.tool()
    def game_build_sites(item:str,radius:int=4,direction:int=0)->dict:
        """Find up to eight valid nearby placement candidates. Avoid manually probing rings of positions."""
        return Client().request('build_sites',{'item':item,'radius':radius,'direction':direction})

    @mcp.tool()
    def game_spatial(entities:list[dict])->dict:
        """Inspect up to 64 referenced entities, actual belt/fluid edges and electric network IDs. No invented proximity connections."""
        return Client().request('spatial',{'entities':entities})

    @mcp.tool()
    def game_execute_order(order_id:str,objective:str,actions:list[dict],checks:list[dict])->dict:
        """Resume a persistent work order, bounded to 35 seconds. Actions: {operation,arguments}. Checks: inventory {kind,item,minimum}; entity {kind,entity,status}; technology {kind,name}; launches {kind,minimum}. Same ID requires identical plan. Each step is receipted; completed requires all postconditions. Never starts another active order."""
        return run_order(order_id,objective,actions,checks)

    @mcp.tool()
    def game_abandon_order(order_id:str)->dict:
        """Abandon a blocked plan after reconciling/cancelling its character job. Does not undo game actions or delete receipts."""
        return release_order(order_id)

    def machine_order(order_id,unit_number,inventory,item,count,extract):
        actions=[{'operation':'approach','arguments':{'unit_number':unit_number}},
                 {'operation':'transfer','arguments':{'unit_number':unit_number,'inventory':inventory,'item':item,'count':count,'direction':'extract' if extract else 'insert'}}]
        return run_order(order_id,('Collect' if extract else 'Supply')+' '+str(count)+' '+item,
                         actions,[{'kind':'transferred','action_id':order_id+'-1','minimum':count}])

    @mcp.tool()
    def game_supply_machine(order_id:str,unit_number:int,inventory:str,item:str,count:int)->dict:
        """Execute/resume approach-and-supply, verifying the transfer receipt quantity even if the machine consumes the material. A short transfer blocks the order."""
        return machine_order(order_id,unit_number,inventory,item,count,False)

    @mcp.tool()
    def game_collect_machine(order_id:str,unit_number:int,inventory:str,item:str,count:int)->dict:
        """Execute/resume approach-and-collect with measured transferred quantity. Uses actual output inventory name; never manufactures missing output."""
        return machine_order(order_id,unit_number,inventory,item,count,True)

    @mcp.tool()
    def game_research(technology:str,action_id:str)->dict:
        """Select available science research. Trigger technologies require their actual trigger, not this command."""
        return act('research',{'technology':technology},action_id)

    @mcp.tool()
    def game_set_recipe(unit_number:int,recipe:str,action_id:str)->dict:
        """Set a new recipe-less assembler's recipe; guarded against disrupting existing production."""
        return act('set_recipe',{'unit_number':unit_number,'recipe':recipe},action_id)

    @mcp.tool()
    def game_rotate(unit_number:int,action_id:str,reverse:bool=False)->dict:
        """Rotate an unprotected runner-owned entity, then inspect its connections."""
        return act('rotate',{'unit_number':unit_number,'reverse':reverse},action_id)

    @mcp.tool()
    def game_launch(unit_number:int,action_id:str)->dict:
        """Request a rocket launch. Only subsequent launch evidence proves completion."""
        return act('launch',{'unit_number':unit_number},action_id)

    @mcp.tool()
    def game_cancel(action_id:str)->dict:
        """Cancel the character's active job; production can continue."""
        return act('cancel',{},action_id)

    @mcp.tool()
    def game_checkpoint(action_id:str)->dict:
        """Request an asynchronous save. Receipt is not proof that disk writing finished."""
        return act('checkpoint',{},action_id)

    @mcp.tool()
    def game_pickup(x:float,y:float,action_id:str)->dict:
        """Collect an item-on-ground stack within normal reach, including drill output."""
        return act('pickup',{'name':'item-on-ground','position':{'x':x,'y':y}},action_id)

    @mcp.tool()
    def game_register_module(module_id:str,purpose:str,bounds:list[float],entities:list[dict],action_id:str,depends_on:list[str]|None=None,ports:list|None=None)->dict:
        """Protect a measured, working production module and record its dependencies/ports."""
        return act('register_module',{'id':module_id,'purpose':purpose,'bounds':bounds,'entities':entities,'depends_on':depends_on or [],'ports':ports or []},action_id)

    @mcp.tool()
    def game_resume_order(order_id:str)->dict:
        """Resume exact persisted work-order intent without resending its actions. World/rollback guards and original receipt IDs remain enforced."""
        from .orders import resume_order
        return compact_order(resume_order(order_id))

    @mcp.tool()
    def game_wait_for_change(max_seconds:float=10)->dict:
        """Wait up to 10 seconds for inventory, job, health, research or launch changes; return compact measured deltas. Does not speed up the game. Useful while production runs."""
        from .feedback import wait_for_change
        return wait_for_change(Client(),max_seconds)
