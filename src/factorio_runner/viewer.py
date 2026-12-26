"""Camera-only controls through the trusted host, without changing the AI character."""
import json
from .client import Client
from .config import ROOT


def camera_command(character, player=None, follow=True, seconds=86400):
    if isinstance(character,bool) or not isinstance(character,int) or character<=0:
        raise ValueError('Invalid AI character identity')
    if isinstance(seconds,bool) or not isinstance(seconds,int) or not 1<=seconds<=604800:
        raise ValueError('Follow duration must be 1..604800 seconds')
    # Encode names as byte escapes, which work in Factorio Lua without shell interpolation.
    name='nil' if player is None else '"'+''.join('\\%03d'%b for b in player.encode('utf-8'))+'"'
    select=(f'local wanted={name}; local p; '
            'if wanted then p=game.get_player(wanted) else '
            'assert(#game.connected_players==1,"Specify --player when zero or multiple viewers are connected"); '
            'p=game.connected_players[1] end; '
            'assert(p and p.connected,"Viewer is not connected to this server"); ')
    if follow:
        action=(f'local target=game.get_entity_by_unit_number({character}); '
                'assert(target and target.valid and target.type=="character","AI character unavailable"); '
                'assert(p.surface==target.surface,"Viewer must be on the AI character surface"); '
                'assert(p.controller_type~=defines.controllers.cutscene,"Already viewing a cutscene; run unfollow before restarting follow"); '
                'p.set_controller{type=defines.controllers.cutscene,waypoints={{target=target,'
                f'transition_time=30,time_to_wait={seconds*60},zoom=1}}}},start_zoom=1}}; ')
    else:
        action=('assert(p.controller_type==defines.controllers.cutscene,"Viewer is not in follow/cutscene mode"); '
                'p.exit_cutscene(); ')
    return '/silent-command '+select+action+'rcon.print(helpers.table_to_json({ok=true,player=p.name,following='+('true' if follow else 'false')+'}))'


def set_follow(root=ROOT, player=None, follow=True, seconds=86400):
    client=Client(root)
    hello=client.request('hello')
    result=json.loads(client.rcon.command(camera_command(hello['character'],player,follow,seconds)).strip())
    if not result.get('ok'):
        raise RuntimeError(result.get('error','Camera command failed'))
    return result
