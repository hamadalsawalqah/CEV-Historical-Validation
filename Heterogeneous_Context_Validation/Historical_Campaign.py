"""Frozen cohort launcher. Internet-enabled Docker host required."""
import argparse,collections,hashlib,json,os,pathlib,re,shutil,subprocess,tempfile
P=pathlib.Path;ROOT=P(__file__).resolve().parent;H=lambda b:hashlib.sha256(b).hexdigest()
def digest(p):return H(P(p).read_bytes())
def load(p):return json.loads(P(p).read_text())
def dump(p,x):P(p).write_text(json.dumps(x,indent=2,sort_keys=True)+'\n')
def plan():
    p=ROOT/'Frozen_Historical_Plan.json';assert digest(p)==(ROOT/'Frozen_Historical_Plan.sha256').read_text().strip();d=load(p);assert digest(ROOT/'Prior_Selection.json')==d['prior_selection_sha256'];old=load(ROOT/'Prior_Selection.json');assert len(old['eligible'])==501
    cases=d['cases'];assert digest(ROOT/'Selection_Frame.json')==d['selection_frame_sha256'];frame=load(ROOT/'Selection_Frame.json');assert len(frame)==501 and len({r['id'] for r in frame})==501;assert len(cases)==25 and len({c['id'] for c in cases})==25;assert not {c['id'] for c in cases}&{x['project']+'/'+str(x['bug_id']) for x in old['selected']};assert {c['id'] for c in cases}=={r['id'] for pr in set(x['project'] for x in frame if x['eligible']) for r in sorted((x for x in frame if x['eligible'] and x['project']==pr),key=lambda x:x['rank'])[:2]}
    for c in cases:
        m=ROOT/'Metadata'/c['project']/c['bug_id'];assert digest(m/'project.info')==c['project_info_sha256']
        for n,h in c['metadata_sha256'].items():assert digest(m/n)==h
    return d
def environment_recipes(p):
    f=ROOT/'Environment_Recipes.json';assert digest(f)==(ROOT/'Environment_Recipes.sha256').read_text().strip()
    a=load(f);assert a['frozen_plan_sha256']==digest(ROOT/'Frozen_Historical_Plan.json');r=a['recipes'];assert set(r)=={c['id'] for c in p['cases']}
    for c in p['cases']:
        e=r[c['id']];assert (e['project'],e['python'],e['family'])==(c['project'],c['python'],c['family'])
        if e['prior_case'] is None:
            assert e['recipe']=='ORIGINAL_SETUP' and e['image']=='python:'+c['python'] and not e['constraints'] and e['image_id'] is None
        else:
            assert e['prior_case'] not in r and e['prior_case'].split('/')[0]==c['project'];assert e['recipe'] in ('REPLAY_MATERIALIZED','PINNED_BUILD_NO_ISOLATION','LINUX_PLATFORM_REQUIREMENTS','STDLIB_UNittest_LOCAL_SUBJECT');assert re.fullmatch(r'python@sha256:[a-f0-9]{64}',e['image']) and re.fullmatch(r'sha256:[a-f0-9]{64}',e['image_id']);assert re.fullmatch(r'[a-f0-9]{64}',e['prior_artifact_sha256'])
    return r

def cmd(a,log,timeout=600,check=True):
    a=list(map(str,a));env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null')
    with P(log).open('ab') as f:
        f.write(('\n$ '+repr(a)+'\n').encode());f.flush()
        try:r=subprocess.run(a,stdout=f,stderr=subprocess.STDOUT,env=env,timeout=timeout);rc=r.returncode
        except subprocess.TimeoutExpired:f.write(b'\nTIMEOUT\n');rc=124
        except OSError as e:f.write(str(e).encode());rc=127
    if check and rc:raise RuntimeError('%s returned %s'%(a[0],rc))
    return rc
def git(r,*a):return subprocess.check_output(['git','-C',str(r),*a],text=True,env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null')).strip()
def safe(s):assert s and not P(s).is_absolute() and '..' not in P(s).parts and '.git' not in P(s).parts;return s
def tracked(root):
    files=subprocess.check_output(['git','-C',str(root),'ls-files','-z']).decode().split('\0');return H(json.dumps([(x,'symlink:'+os.readlink(root/x) if (root/x).is_symlink() else digest(root/x) if (root/x).is_file() else 'MISSING') for x in files if x]).encode())
def reconstruct(case,cache,root,state,log):
    cmd(['git','clone','--no-checkout','--no-hardlinks',cache,root],log);cmd(['git','-C',root,'-c','core.autocrlf=false','checkout','--detach',case['commits']['buggy']],log);fixed=case['commits']['fixed'];paths=set(case['tests'])
    if state=='fixed':paths.update(x for x in case['changed_paths'] if git(cache,'ls-tree',fixed,'--',safe(x)))
    for x in sorted(paths):assert git(cache,'ls-tree',fixed,'--',safe(x));cmd(['git','-C',root,'restore','--source',fixed,'--staged','--worktree','--',x],log)
    blobs={x:git(root,'hash-object','--',x) for x in case['tests']};assert blobs==case['test_blobs'];return dict(tree=git(root,'write-tree'),test_blobs=blobs,tracked=tracked(root))
def inventory(x):return sorted(s.strip() for s in x if s.strip() and not s.startswith('#'))
def docker(root,meta,out,image,network):
    a=['docker','run','--rm','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','512','--memory','5g','--cpus','2','--user',str(os.getuid())+':'+str(os.getgid()),'-e','HOME=/work/.cev-home','-e','TZ=UTC','-e','LC_ALL=C.UTF-8','-v',str(root)+':/work','-v',str(meta)+':/metadata:ro','-v',str(ROOT)+':/campaign:ro','-v',str(out.resolve())+':/result','-w','/work'];return a+([] if network else ['--network','none'])+[image]
def decisions(p,obs):
    keys={(o['state'],o['profile'],o['rep']):o['status'] for o in obs};assert len(keys)==len(obs)==2*len(p['profiles'])*p['repetitions'] and set(keys.values())<={'PASS','FAIL','UNAVAILABLE'};parts={};partial={};cells={}
    for pr in p['profiles']:
        k=pr['id'];v={s:[keys[s,k,r] for r in range(p['repetitions'])] for s in p['states']};ag={s:x[0] if len(set(x))==1 else 'UNAVAILABLE' for s,x in v.items()};f,b=ag['fixed'],ag['buggy'];cells[k]=v;parts[k]='UNAVAILABLE' if 'UNAVAILABLE' in (f,b) else 'SUPPORT' if (f,b)==('PASS','FAIL') else 'COUNTEREVIDENCE';partial[k]='COUNTEREVIDENCE' if f=='FAIL' or b=='PASS' else parts[k]
    scope=lambda d:'REFUTED' if 'COUNTEREVIDENCE' in d.values() else 'UNIDENTIFIABLE' if 'UNAVAILABLE' in d.values() else 'CERTIFIED'
    return dict(cells=cells,partition=parts,partial_partition=partial,decision=scope(parts),partial_decision=scope(partial),baseline_support=parts['baseline']=='SUPPORT',mixed_witness={'SUPPORT','COUNTEREVIDENCE'}<=set(parts.values()),valid_observations=sum(o['status']!='UNAVAILABLE' for o in obs))
def complete(p,obs,reason):
    seen={(o['state'],o['profile'],o['rep']):o for o in obs};assert len(seen)==len(obs) and set(seen)<={(s,k['id'],r) for s in p['states'] for k in p['profiles'] for r in range(p['repetitions'])};return [seen.get((s,k['id'],r),dict(state=s,profile=k['id'],rep=r,status='UNAVAILABLE',reason=reason,evidence=[])) for s in p['states'] for k in p['profiles'] for r in range(p['repetitions'])]
def run(p,c,out):
    out.mkdir(parents=True,exist_ok=False);log=out/'Host_Execution.log';result=dict(id=c['id'],plan_sha256=digest(ROOT/'Frozen_Historical_Plan.json'),states={},commits=c['commits'],status='UNAVAILABLE',reason=None);obs=[]
    try:
        recipe=environment_recipes(p)[c['id']];result['environment_recipe']=recipe;result['environment_recipe_sha256']=digest(ROOT/'Environment_Recipes.json');image=recipe['image'];cmd(['docker','pull',image],log,420);ins=json.loads(subprocess.check_output(['docker','image','inspect',image],text=True))[0]
        if recipe['prior_case'] is not None:
            assert image in ins['RepoDigests'] and ins['Id']==recipe['image_id'],'historical image identity mismatch'
        else:image=ins['RepoDigests'][0]
        assert re.fullmatch(r'python@sha256:[a-f0-9]{64}',image);result['image']=dict(reference=image,id=ins['Id']);assert subprocess.check_output(['docker','run','--rm','--network','none',image,'python','-c','import platform;print(platform.python_version())'],text=True).strip()==c['python']
        with tempfile.TemporaryDirectory(prefix='cev-heldout-') as t:
            w=P(t);cache=w/'objects';cache.mkdir();cmd(['git','init',cache],log);cmd(['git','-C',cache,'remote','add','origin','https://github.com/'+c['repository']+'.git'],log)
            for s,commit in c['commits'].items():
                cmd(['git','-C',cache,'fetch','--no-tags','--depth=1','origin',commit],log,300);assert git(cache,'rev-parse','FETCH_HEAD')==commit;cmd(['git','-C',cache,'update-ref','refs/heads/'+s,commit],log)
            c=dict(c,changed_paths=git(cache,'diff-tree','--no-commit-id','--name-only','-r',c['commits']['buggy'],c['commits']['fixed']).splitlines(),test_blobs={x:git(cache,'rev-parse',c['commits']['fixed']+':'+safe(x)) for x in c['tests']});result['commit_trees']={s:git(cache,'rev-parse',h+'^{tree}') for s,h in c['commits'].items()};result['test_blobs']=c['test_blobs'];meta=ROOT/'Metadata'/c['project']/c['bug_id'];roots={}
            for s in p['states']:
                sr=out/s;sr.mkdir();root=w/s;roots[s]=root;rec=reconstruct(c,cache,root,s,log);result['states'][s]=rec;rec['setup_exit']=cmd(docker(root,meta,sr,image,True)+['python','/campaign/Prepare_Historical_Environment.py',c['project'],c['family'],c['python'],c['id']],sr/'Setup.log',1200,False);rec['setup']=load(sr/'SETUP.json') if (sr/'SETUP.json').exists() else {};assert rec['setup_exit']==0 and rec['setup'].get('status')=='MATERIALIZED';assert tracked(root)==rec['tracked'],'tracked source changed during setup'
            a,b=(result['states'][s] for s in p['states']);assert a['tree']!=b['tree'] and a['test_blobs']==b['test_blobs'];assert inventory(a['setup']['packages'])==inventory(b['setup']['packages']),'paired dependency inventories differ';dump(out/'Pre_Execution_Plan.json',result);result['pre_execution_plan_sha256']=digest(out/'Pre_Execution_Plan.json')
            for s in p['states']:
                root=roots[s];sr=out/s;rec=result['states'][s];rc=cmd(docker(root,meta,sr,image,False)+['python','/campaign/Measure_Historical_Targets.py',c['id'],s],sr/'Measurement.log',5400,False);rec['measurement_exit']=rc;part=load(sr/'Observations.json') if (sr/'Observations.json').exists() else [];rec['tracked_after']=tracked(root);good=rc==0 and rec['tracked_after']==rec['tracked'] and all((sr/n).exists() and inventory(load(sr/n))==inventory(rec['setup']['packages']) for n in ('Environment_Before.json','Environment_After.json'))
                for o in part:
                    if not good:o['status']='UNAVAILABLE';o['reason']='POST_EXECUTION_INTEGRITY_OR_COMPLETION_FAILURE';continue
                    if o['status']=='UNAVAILABLE':continue
                    for ev in o['evidence']:
                        try:
                            d=load(sr/ev['receipt']);subjects=[r['subject'] for r in d['rows'] if r['when']=='call'] if 'rows' in d else [d['subject']]
                            assert subjects
                            for a in subjects:
                                assert a['path'].startswith('/work/') and not a['path'].startswith('/work/env/');f=root/a['path'][6:];assert f.resolve().is_relative_to(root.resolve()) and digest(f)==a['sha256']
                        except Exception:o['status']='UNAVAILABLE';o['reason']='IMPORTED_SUBJECT_FILE_BINDING_FAILED'
                obs+=part
            result['status']='ATTEMPTED'
    except Exception as e:result['reason']=str(e) or type(e).__name__;obs=[dict(o,status='UNAVAILABLE',reason='CASE_INTEGRITY_FAILURE') for o in obs]
    obs=complete(p,obs,result['reason'] or 'MISSING_RECEIPT');result['observations']=obs;result.update(decisions(p,obs));dump(out/'Case_Result.json',result);print(c['id'],result['decision'],result['valid_observations'],flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--matrix',action='store_true');ap.add_argument('--case');ap.add_argument('--out',default='result');a=ap.parse_args();p=plan()
    if a.matrix:print(json.dumps({'include':[{'case':c['id'],'artifact':c['project']+'-'+c['bug_id']} for c in p['cases']]}))
    elif a.case:run(p,next(c for c in p['cases'] if c['id']==a.case),P(a.out).resolve())
    else:print('FROZEN_PLAN_PASS',len(p['cases']),len(p['cases'])*24)
