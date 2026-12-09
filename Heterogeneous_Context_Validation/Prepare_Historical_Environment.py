"""Runs only dependency/setup commands inside an exact historical Python container.
No target invocation. Preliminary materialization, not a qualified execution plan."""
from __future__ import print_function
import hashlib, json, os, pathlib, platform, re, subprocess, sys
W=pathlib.Path('/work'); M=pathlib.Path('/metadata'); O=pathlib.Path('/result')
project,family,expected,case_id=sys.argv[1:5]; recipe=json.loads(pathlib.Path('/campaign/Environment_Recipes.json').read_text())['recipes'][case_id]; assert (project,family,expected)==(recipe['project'],recipe['family'],recipe['python']); r={'python':platform.python_version(),'target_executions':0,'status':'HOLD','adjustments':[],'commands':[],'environment_recipe':recipe}
def write(): (O/'SETUP.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n')
def run(args,env):
    print('SETUP_COMMAND',repr(args),flush=True); p=subprocess.run(args,cwd=str(W),env=env); r['commands'].append({'argv':args,'exit':p.returncode}); write(); return p.returncode

def req_text(p):
    raw=p.read_bytes();return raw.decode('utf-16') if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else raw.decode('utf-8-sig')
try:
    assert r['python']==expected
    (W/'.cev-home').mkdir(exist_ok=True)
    env=dict(os.environ,HOME=str(W/'.cev-home'),PIP_DISABLE_PIP_VERSION_CHECK='1',PIP_NO_INPUT='1',PYTHONDONTWRITEBYTECODE='1')
    assert run([sys.executable,'-m','venv','env'],env)==0
    py=str(W/'env/bin/python'); env['PATH']=str(W/'env/bin')+':'+env.get('PATH',''); env['VIRTUAL_ENV']=str(W/'env')
    if recipe['recipe']=='REPLAY_MATERIALIZED' and recipe['constraints']:
        f=W/'cev_replay_constraints.txt';f.write_text('\n'.join(recipe['constraints'])+'\n');env['PIP_CONSTRAINT']=str(f);(O/'CONSTRAINTS.txt').write_text(f.read_text())
    # Explicit build-tool bootstrap; identical policy across source states.
    assert run([py,'-m','pip','install','pip==21.3.1','setuptools==59.6.0','wheel==0.37.1'],env)==0
    aliases={project.lower().replace('_','-')}; aliases.update({'ansible-base'} if project=='ansible' else set()); aliases.update({'youtube-dl'} if project=='youtube-dl' else set())
    raw=req_text(M/'requirements.txt'); lines=[]; self_req=False
    for line in raw.splitlines():
        s=line.strip()
        if not s or s.startswith('#'): continue
        if s.lower()=='pkg-resources==0.0.0': r['adjustments'].append({'original':s,'action':'omit non-distributable package inventory placeholder'}); continue
        if recipe['recipe']=='LINUX_PLATFORM_REQUIREMENTS' and s.lower()=='pywin32==227': r['adjustments'].append({'original':s,'action':'exclude Windows-only dependency on Linux'}); continue
        egg=re.search(r'#egg=([^\s&]+)',s,re.I)
        name=(egg.group(1) if egg else re.split(r'[<>=!~\[\s]',s,1)[0]).lower().replace('_','-')
        if name in aliases:
            r['adjustments'].append({'original':s,'action':'replace subject package with local reconstructed source; no remote subject install'}); self_req=True; continue
        lines.append(s)
    req=W/'cev_normalized_requirements.txt'; req.write_text('\n'.join(lines)+'\n'); (O/'NORMALIZED_REQUIREMENTS.txt').write_text(req.read_text())
    if lines: assert run([py,'-m','pip','install','-r',str(req)],env)==0
    if self_req:
        extra=['--no-build-isolation'] if recipe['recipe']=='PINNED_BUILD_NO_ISOLATION' else []
        assert run([py,'-m','pip','install','--no-deps']+extra+['-e','.'],env)==0
    if (M/'setup.sh').exists():
        script=W/'cev_native_setup.sh'; text=req_text(M/'setup.sh').replace('\r\n','\n')
        if recipe['recipe']=='STDLIB_UNittest_LOCAL_SUBJECT':
            lines=[]
            for line in text.splitlines():
                if line.strip()=='pip install unittest':r['adjustments'].append({'original':line,'action':'standard-library unittest'});continue
                if line.strip()=='pip install tornado':r['adjustments'].append({'original':line,'action':'install reconstructed local subject'});line='python -m pip install --no-deps -e .'
                lines.append(line)
            text='\n'.join(lines)+'\n'
        script.write_text(text);(O/'EFFECTIVE_SETUP.sh').write_text(text)
        assert run(['bash','-e',str(script)],env)==0
    # Inspect installed environment without importing the subject or running tests.
    p=subprocess.run([py,'-m','pip','freeze','--all'],cwd=str(W),env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True); assert p.returncode==0
    r['packages']=p.stdout.splitlines(); (O/'PIP_FREEZE.txt').write_text(p.stdout)
    p=subprocess.run([py,'-m','pip','check'],cwd=str(W),env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,universal_newlines=True); (O/'PIP_CHECK.txt').write_text(p.stdout); r['pip_check_exit']=p.returncode
    if family in ('pytest','tox'):
        p=subprocess.run([py,'-m','pip','show',family],cwd=str(W),env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,universal_newlines=True); (O/'TEST_TOOL.txt').write_text(p.stdout); r['test_tool_installed']=p.returncode==0
        assert p.returncode==0,'native test tool not installed'
    else: r['test_tool_installed']=True
    assert r['pip_check_exit']==0,'dependency inconsistency'
    r['status']='MATERIALIZED';write()
except BaseException as e:
    r['reason']=repr(e);write();sys.exit(2)
