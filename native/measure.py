"""Run original selected test commands in the already materialized state.
Python 3.6+ compatible; no downloads or environment repair during observation."""
import collections, hashlib, json, os, pathlib, platform, signal, subprocess, sys, time
N=pathlib.Path('/native'); O=pathlib.Path('/result'); W=pathlib.Path('/work')

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def classify_pytest(receipt,rc,seed,expected):
    if rc not in (0,1) or receipt.get('hashseed')!=str(seed):return 'UNAVAILABLE'
    nodes=collections.defaultdict(list)
    for r in receipt.get('rows',[]):
        if r.get('wasxfail') or r.get('when') not in ('setup','call','teardown') or r.get('outcome') not in ('passed','failed'):return 'UNAVAILABLE'
        nodes[r['nodeid']].append((r['when'],r['outcome']))
    match=lambda n,e:n==e or n.startswith(e+'[')
    if not nodes or not all(any(match(n,e) for n in nodes) for e in expected) or not all(any(match(n,e) for e in expected) for n in nodes):return 'UNAVAILABLE'
    fails=False
    for rr in nodes.values():
        if len(rr)!=3 or [a for a,b in rr]!=['setup','call','teardown'] or rr[0][1]!='passed' or rr[2][1]!='passed':return 'UNAVAILABLE'
        fails |= rr[1][1]=='failed'
    return 'FAIL' if fails and rc==1 else 'PASS' if not fails and rc==0 else 'UNAVAILABLE'
def classify_unittest(d,rc,seed,target):
    if d.get('hashseed')!=str(seed) or d.get('target')!=target or d.get('loader_errors'):return 'UNAVAILABLE'
    if d.get('events')==[[target,'start'],[target,'pass'],[target,'stop']] and rc==0:return 'PASS'
    if d.get('events')==[[target,'start'],[target,'call_assertion'],[target,'stop']] and rc==1:return 'FAIL'
    return 'UNAVAILABLE'
def combine(statuses):return 'UNAVAILABLE' if not statuses or 'UNAVAILABLE' in statuses else 'FAIL' if 'FAIL' in statuses else 'PASS'
def dump(p,d):p.write_text(json.dumps(d,indent=2,sort_keys=True)+'\n')
def execute(case,seed,rep,idx,argv):
    base=O/('seed_%d_rep_%d_cmd_%d'%(seed,rep,idx)); receipt=base.with_suffix('.json'); log=base.with_suffix('.log')
    env=dict(os.environ,HOME='/work/.cev-home',TZ='UTC',LC_ALL='C.UTF-8',PYTHONHASHSEED=str(seed),PYTHONDONTWRITEBYTECODE='1',PATH='/work/env/bin:'+os.environ.get('PATH',''),VIRTUAL_ENV='/work/env',PYTHONPATH=':'.join(['/native']+case['pythonpath']+['/work']),CEV_PHASE_RECEIPT=str(receipt))
    for k in ('PYTEST_ADDOPTS','PYTEST_PLUGINS','PYTHONHOME'):env.pop(k,None)
    cmd=['/work/env/bin/python','-m','pytest','-p','cev_phase_receipt']+argv if case['family']=='pytest' else ['/work/env/bin/python','/native/unittest_receipt.py',argv[0],str(receipt)]
    rc=None;t=time.monotonic();timed=False
    with log.open('wb') as f:
        try:
            p=subprocess.Popen(cmd,cwd=str(W),env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
            try:rc=p.wait(timeout=120)
            except subprocess.TimeoutExpired:
                timed=True;os.killpg(p.pid,signal.SIGKILL);p.wait()
            finally:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
        except OSError as e:f.write(str(e).encode())
    seconds=time.monotonic()-t
    try:
        d=json.loads(receipt.read_text());status=classify_pytest(d,rc,seed,[a for a in argv if '::' in a]) if case['family']=='pytest' else classify_unittest(d,rc,seed,argv[0])
    except (OSError,ValueError,KeyError,TypeError):status='UNAVAILABLE'
    return {'command':argv,'effective_command':cmd,'exit':rc,'seconds':seconds,'timed_out':timed,'status':status,'receipt':receipt.name if receipt.exists() else None,'receipt_sha256':sha(receipt) if receipt.exists() else None,'log':log.name,'log_sha256':sha(log)}
def main():
    plan=json.loads((N/'PLAN.json').read_text());case=next(c for c in plan['cases'] if c['id']==sys.argv[1]);state=sys.argv[2]
    assert case['family'] in ('pytest','unittest') and len(case['commands'])>0
    assert platform.python_version()==case['prior']['python_requested']
    setup=json.loads((O/'SETUP.json').read_text());mode=setup['inventory_mode']
    def snapshot():
        argv=['/work/env/bin/python','-m','pip']+(['freeze','--all'] if mode=='pip_freeze' else ['list','--format=json'])
        q=subprocess.run(argv,cwd=str(W),stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True)
        if q.returncode:raise RuntimeError('environment inventory unavailable')
        return q.stdout.splitlines() if mode=='pip_freeze' else sorted(x['name'].lower()+'=='+x['version'] for x in json.loads(q.stdout))
    dump(O/'ENV_BEFORE.json',snapshot())
    obs=[]
    for seed in plan['seeds']:
        for rep in range(plan['reps']):
            evidence=[execute(case,seed,rep,i,a) for i,a in enumerate(case['commands'])];obs.append({'state':state,'seed':seed,'rep':rep,'status':combine([e['status'] for e in evidence]),'evidence':evidence})
            dump(O/'OBSERVATIONS.json',obs)
    dump(O/'ENV_AFTER.json',snapshot())
if __name__=='__main__':main()
