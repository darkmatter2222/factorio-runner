"""Durable intent records. Never used as proof of game outcomes."""
import json
import sqlite3
from pathlib import Path

class Memory:
    def __init__(self, root):
        path=Path(root)/'runtime/memory.sqlite3'
        path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.execute('CREATE TABLE IF NOT EXISTS notes (world TEXT, key TEXT, value TEXT, PRIMARY KEY(world,key))')

    def put(self, world, key, value):
        if not key or len(key)>200:
            raise ValueError('Memory key must be 1..200 characters')
        body=json.dumps(value,allow_nan=False)
        if len(body)>65536:
            raise ValueError('Memory record exceeds 64KB')
        with self.db:
            self.db.execute('INSERT INTO notes VALUES (?,?,?) ON CONFLICT(world,key) DO UPDATE SET value=excluded.value',(world,key,body))
        return value

    def get(self, world):
        return {k:json.loads(v) for k,v in self.db.execute('SELECT key,value FROM notes WHERE world=? ORDER BY key',(world,))}
