"""Spectator controls use the same versioned, receipted bridge as gameplay."""
import time
from .client import Client
from .config import ROOT


def set_follow(root=ROOT, player=None, follow=True):
    client=Client(root)
    client.request('hello')
    return client.request('follow' if follow else 'unfollow',
                          {'player':player} if player else {},
                          'camera-'+str(time.time_ns()))
