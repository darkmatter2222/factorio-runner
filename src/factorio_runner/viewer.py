"""Spectator controls use the same versioned, receipted bridge as gameplay."""
import time
import math
from .client import Client
from .config import ROOT


def set_follow(root=ROOT, player=None, follow=True, zoom=None):
    if zoom is not None and (not follow or isinstance(zoom, bool) or
                             not isinstance(zoom, (int, float)) or
                             not math.isfinite(zoom) or not .25 <= zoom <= 4):
        raise ValueError('Follow zoom must be a number from 0.25 to 4')
    arguments={'player':player} if player else {}
    if zoom is not None:arguments['zoom']=zoom
    client=Client(root)
    client.request('hello')
    return client.request('follow' if follow else 'unfollow',
                          arguments,
                          'camera-'+str(time.time_ns()))
