"""Readable console events and rotating diagnostic logs, without model transcripts."""
import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit, urlunsplit
from ..config import write_json
from .stream import Console


def safe_endpoint(url):
    parts=urlsplit(url)
    host=parts.hostname or ''
    if ':' in host:host='['+host+']'
    if parts.port:host+=':'+str(parts.port)
    return urlunsplit((parts.scheme,host,parts.path,'',''))


def format_event(event):
    stamp=datetime.datetime.fromtimestamp(event.get('time',time.time())).astimezone().strftime('%H:%M:%S')
    kind=event['event'];tick=' tick='+str(event['tick']) if 'tick' in event else ''
    fields={k:v for k,v in event.items() if k not in ('event','time','timestamp','tick')}
    parts=[]
    for k,v in fields.items():
        if v is None:continue
        value=v if isinstance(v,str) else json.dumps(v,ensure_ascii=True,separators=(',',':'))
        value=value.replace('\n',' ').replace('\r',' ').replace('\x1b','')
        parts.append(k+'='+value[:1600])
    return f'[{stamp}]{tick} {kind.upper().replace("_"," ")} | '+ ' | '.join(parts)


class RunLog:
    def __init__(self,root,json_console=False,max_bytes=5_000_000,backups=3,*,verbose=False,no_color=False):
        self.root=Path(root)/'runtime';self.root.mkdir(parents=True,exist_ok=True)
        self.json_console=json_console;self.lock=threading.Lock();self.closed=False
        self.text=logging.Logger('player-text-'+str(id(self)));self.data=logging.Logger('player-data-'+str(id(self)))
        for logger,name in ((self.text,'player.log'),(self.data,'player.jsonl')):
            handler=RotatingFileHandler(self.root/name,maxBytes=max_bytes,backupCount=backups,encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(message)s'));logger.addHandler(handler)
        self.console=None if json_console else Console(verbose,no_color)
    def emit(self,event):
        event={'time':time.time(),**event}
        event['timestamp']=datetime.datetime.fromtimestamp(event['time'],datetime.timezone.utc).isoformat()
        line=format_event(event);raw=json.dumps(event,ensure_ascii=True)
        with self.lock:
            if self.closed:return
            self.text.info(line);self.data.info(raw)
            if event['event']=='model_invalid':write_json(self.root/'last-model-error.json',event)
            try:
                output=raw if self.json_console else self.console.render(event,line)
            except Exception:
                # Display failures must not interrupt an in-flight action.
                output='Event details in runtime/player.log'
            if output is not None:
                try:
                    try:print(output,flush=True)
                    except UnicodeEncodeError:print(output.encode('ascii','replace').decode(),flush=True)
                except (ValueError,OSError):
                    # A disconnected stream must not stop gameplay or file logging.
                    pass
    def close(self):
        with self.lock:
            if self.closed:return
            self.closed=True
            if self.console and self.console.restore:self.console.restore()
            for logger in (self.text,self.data):
                for handler in logger.handlers:handler.close()
