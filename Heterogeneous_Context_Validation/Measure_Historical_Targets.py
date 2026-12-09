"""Python 3.6-compatible target runner; no installation or target repair."""
import collections,hashlib,json,os,pathlib,signal,subprocess,sys,tempfile,time,re
P=pathlib.Path; N=P('/campaign');O=P('/result');W=P('/work')
H=lambda b:hashlib.sha256(b).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,indent=2,sort_keys=True)+'\n')
def good_context(c,p,version):
    if not c or c.get('python')!=version or c.get('env')!={k:p[k] for k in ('TZ','LC_ALL','PYTHONUTF8','PYTHONHASHSEED')}:return False
    enc=c.get('encoding','').lower().replace('-','').replace('_','');expected='ascii' if p['id']=='encoding' else 'utf8'
    if expected=='ascii' and enc not in ('ascii','ansix3.41968','usascii'):return False
    if expected=='utf8' and enc!='utf8':return False
    return c.get('tzname')==(['PST','PDT'] if p['id']=='timezone' else ['UTC','UTC'])
def good_subject(d):
    path=(d or {}).get('path') or '';return path.startswith('/work/') and not path.startswith('/work/env/') and bool(re.fullmatch('[a-f0-9]{64}',(d or {}).get('sha256') or ''))
def good_file(f,case):return f in ['/work/'+x for x in case['tests']]
TECHNICAL=re.compile(r'Temporary failure in name resolution|Name or service not known|Network is unreachable|Connection refused|No route to host|Could not resolve host|NameResolutionError|ModuleNotFoundError|ImportError:|MemoryError|No space left on device|ReadTimeout|ConnectTimeout',re.I)
def classify(d,rc,case,p,targets,log):
    if rc not in (0,1) or not good_context(d.get('context'),p,case['python']) or TECHNICAL.search(log):return 'UNAVAILABLE'
    if case['family']=='unittest':
        t=targets[0];events=d.get('events');files=d.get('target_files',[])
        if d.get('loader_errors') or len(files)!=1 or not good_file(files[0],case) or not good_subject(d.get('subject')):return 'UNAVAILABLE'
        if events==[[t,'start'],[t,'pass'],[t,'stop']] and rc==0:return 'PASS'
        if events==[[t,'start'],[t,'call_assertion'],[t,'stop']] and rc==1:return 'FAIL'
        return 'UNAVAILABLE'
    groups=collections.defaultdict(list)
    for r in d.get('rows',[]):groups[r['nodeid']].append(r)
    match=lambda n,t:n==t or n.startswith(t+'[')
    if not groups or not all(any(match(n,t) for n in groups) for t in targets) or not all(any(match(n,t) for t in targets) for n in groups):return 'UNAVAILABLE'
    fails=False
    for rows in groups.values():
        if len(rows)!=3 or [r['when'] for r in rows]!=['setup','call','teardown'] or rows[0]['outcome']!='passed' or rows[2]['outcome']!='passed' or any(r['wasxfail'] for r in rows):return 'UNAVAILABLE'
        r=rows[1]
        if not good_file(r['target_file'],case) or not good_context(r['context'],p,case['python']) or not good_subject(r['subject']):return 'UNAVAILABLE'
        if r['outcome']=='failed' and r['assertion']:fails=True
        elif r['outcome']!='passed':return 'UNAVAILABLE'
    return 'FAIL' if fails and rc==1 else 'PASS' if not fails and rc==0 else 'UNAVAILABLE'
def execute(case,p,rep,idx,targets):
    name='%s_round_%d_command_%d'%(p['id'],rep,idx);receipt=O/(name+'.json');log=O/(name+'.log');py='/work/env/bin/python';subject=case['project'].lower().replace('-','_');subject={'pysnooper':'pysnooper','youtube_dl':'youtube_dl'}.get(subject,subject)
    with tempfile.TemporaryDirectory(prefix='cev-observation-') as home:
        env=dict(os.environ,HOME=home,TMPDIR=home,PYTHONCOERCECLOCALE='0',PYTHONDONTWRITEBYTECODE='1',PATH='/work/env/bin:'+os.environ.get('PATH',''),VIRTUAL_ENV='/work/env',PYTHONPATH=':'.join(['/campaign']+['/work/'+x for x in case['pythonpath']]+['/work']),CEV_PHASE_RECEIPT=str(receipt),CEV_SUBJECT=subject,**{k:p[k] for k in ('TZ','LC_ALL','PYTHONUTF8','PYTHONHASHSEED')});env.pop('PYTEST_ADDOPTS',None);env.pop('PYTEST_PLUGINS',None);env.pop('PYTHONHOME',None)
        cmd=[py,'-m','pytest','-p','Pytest_Phase_Receipt']+targets if case['family']=='pytest' else [py,'/campaign/Unittest_Receipt.py',targets[0],str(receipt)]
        start=time.monotonic();rc=None;timed=False
        with log.open('wb') as f:
            try:
                proc=subprocess.Popen(cmd,cwd=str(W),env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
                try:rc=proc.wait(timeout=120)
                except subprocess.TimeoutExpired:timed=True;os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                finally:
                    try:os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
            except OSError as e:f.write(str(e).encode())
        try:status=classify(json.loads(receipt.read_text()),rc,case,p,targets,log.read_text(errors='replace'))
        except (OSError,ValueError,KeyError,TypeError):status='UNAVAILABLE'
        return dict(command=targets,effective_command=cmd,exit=rc,timed_out=timed,seconds=time.monotonic()-start,status=status,receipt=receipt.name if receipt.exists() else None,receipt_sha256=H(receipt.read_bytes()) if receipt.exists() else None,log=log.name,log_sha256=H(log.read_bytes()))
def main():
    plan=json.loads((N/'Frozen_Historical_Plan.json').read_text());case=next(c for c in plan['cases'] if c['id']==sys.argv[1]);state=sys.argv[2];obs=[]
    def inventory():return subprocess.check_output(['/work/env/bin/python','-m','pip','freeze','--all'],cwd=str(W),universal_newlines=True).splitlines()
    dump(O/'Environment_Before.json',inventory())
    for rep in range(plan['repetitions']):
        order=sorted(plan['profiles'],key=lambda p:H((case['id']+'|'+str(rep)+'|'+p['id']).encode()))
        for p in order:
            evidence=[execute(case,p,rep,i,t) for i,t in enumerate(case['commands'])];v=[e['status'] for e in evidence];status='UNAVAILABLE' if not v or 'UNAVAILABLE' in v else 'FAIL' if 'FAIL' in v else 'PASS';obs.append(dict(state=state,profile=p['id'],rep=rep,status=status,evidence=evidence));dump(O/'Observations.json',obs)
    dump(O/'Environment_After.json',inventory())
if __name__=='__main__':main()
