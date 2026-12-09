"""Capture effective process context and loaded subject identity."""
import os,sys,locale,time,hashlib

def probe():
    return dict(env={k:os.environ.get(k) for k in ('TZ','LC_ALL','PYTHONUTF8','PYTHONHASHSEED')},encoding=locale.getpreferredencoding(False),tzname=list(time.tzname),hash_probe=hash('CEV context probe'),python=sys.version.split()[0],utf8_mode=getattr(sys.flags,'utf8_mode',None))

def subject():
    name=os.environ.get('CEV_SUBJECT');m=sys.modules.get(name);f=getattr(m,'__file__',None);path=os.path.realpath(f) if f else None
    if not path or not os.path.isfile(path):return dict(module=name,path=path,sha256=None)
    with open(path,'rb') as h:d=hashlib.sha256(h.read()).hexdigest()
    return dict(module=name,path=path,sha256=d)
