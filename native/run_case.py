"""Single bounded pre-outcome environment reconstruction, then fixed native tests."""
import argparse, collections, hashlib, json, os, pathlib, re, subprocess, sys, tempfile
N=pathlib.Path(__file__).resolve().parent;P=N.parent;sys.path.insert(0,str(P))
from qualify import locked,cmd,git,reconstruct,load,dump,digest,LOCK
SEEDS=[0,1,7,42]; STATES=['fixed','buggy']; REPS=3

def plan():
    pl=load(N/'PLAN.json');rows=locked();assert pl['selection_sha256']==LOCK and pl['seeds']==SEEDS and pl['reps']==REPS and pl['timeout_seconds']==120
    assert [p['id'] for p in pl['cases']]==[r['id'] for r in rows];assert len(rows)==51
    for p,c in zip(pl['cases'],rows):
        assert p['prior']['target_executions']==0 and p['prior']['selection_sha256']==LOCK and p['family']==c['family']
        assert p['prior']['python_verified']==c['python'];assert p['prior']['states']['fixed']['test_blobs']==p['prior']['states']['buggy']['test_blobs']
        assert p['prior']['states']['fixed']['reconstructed_index_tree']!=p['prior']['states']['buggy']['reconstructed_index_tree']
    return rows,pl['cases']
def inv(xs):return sorted(x.strip() for x in xs if x.strip() and not x.startswith('#'))
def tracked_hash(root):
    # Digest all tracked bytes after installation; check source against this snapshot after measurement.
    raw=subprocess.check_output(['git','-C',str(root),'ls-files','-z']); rows=[]
    for name in raw.decode('utf-8').split('\0'):
        if not name:continue
        f=root/name
        if f.is_symlink():h='symlink:'+os.readlink(f)
        elif f.is_file():h=digest(f)
        else:h='MISSING'
        rows.append([name,h])
    return hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()
def cert(obs):
    assert len(obs)==24 and {(o['state'],o['seed'],o['rep']) for o in obs}=={(s,k,r) for s in STATES for k in SEEDS for r in range(REPS)}
    cells={};partition={}
    for k in SEEDS:
        cell={}
        for s in STATES:
            v={o['status'] for o in obs if o['state']==s and o['seed']==k};cell[s]=next(iter(v)) if len(v)==1 else 'UNAVAILABLE'
        cells[str(k)]=cell;f,b=cell['fixed'],cell['buggy'];partition[str(k)]='UNAVAILABLE' if 'UNAVAILABLE' in (f,b) else 'SUPPORT' if (f,b)==('PASS','FAIL') else 'COUNTEREVIDENCE'
    v=set(partition.values());return {'cells':cells,'partition':partition,'decision':'REFUTED' if 'COUNTEREVIDENCE' in v else 'UNIDENTIFIABLE' if 'UNAVAILABLE' in v else 'CERTIFIED','mixed_witness':'SUPPORT' in v and 'COUNTEREVIDENCE' in v,'valid_observations':sum(o['status']!='UNAVAILABLE' for o in obs)}
def docker_args(root,meta,sr,image,network):
    a=['docker','run','--rm','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','512','--memory','5g','--cpus','2','--user',str(os.getuid())+':'+str(os.getgid()),'-e','HOME=/work/.cev-home','-e','TZ=UTC','-e','LC_ALL=C.UTF-8','-v',str(root)+':/work','-v',str(meta)+':/metadata:ro','-v',str(N)+':/native:ro','-v',str(sr.resolve())+':/result','-w','/work']
    if not network:a+=['--network','none']
    return a+[image]
def run(c,p,out):
    out.mkdir(parents=True,exist_ok=False);log=out/'host.log';result={'id':c['id'],'selection_sha256':LOCK,'plan_sha256':digest(N/'PLAN.json'),'recipe':p['recipe'],'overlap':p['overlap'],'states':{},'environment_status':'UNAVAILABLE','observation_status':'NOT_EXECUTED','target_commands_attempted':0};obs=[]
    try:
        if p['recipe'].startswith('HOLD'):raise RuntimeError(p['recipe']+'; retained in denominator')
        image=p['prior']['image']['reference'];assert re.fullmatch(r'python@sha256:[a-f0-9]{64}',image)
        assert cmd(['docker','pull',image],log,timeout=420)==0
        img=json.loads(subprocess.check_output(['docker','image','inspect',image],text=True))[0];assert img['Id']==p['prior']['image']['id'];result['image']=p['prior']['image']
        ver=subprocess.check_output(['docker','run','--rm','--network','none',image,'python','-c','import platform;print(platform.python_version())'],text=True).strip();assert ver==c['python'];result['python']=ver
        with tempfile.TemporaryDirectory(prefix='cev-final-') as tmp:
            w=pathlib.Path(tmp);cache=w/'objects';cache.mkdir();cmd(['git','init',cache],log);cmd(['git','-C',cache,'remote','add','origin','https://github.com/'+c['repository']+'.git'],log)
            for st,rec in c['states'].items():
                assert cmd(['git','-C',cache,'fetch','--no-tags','--depth=1','origin',rec['commit']],log,timeout=300)==0
                assert git(cache,'rev-parse','FETCH_HEAD')==rec['commit'] and git(cache,'rev-parse',rec['commit']+'^{tree}')==rec['tree'];cmd(['git','-C',cache,'update-ref','refs/heads/'+st,rec['commit']],log)
            meta=P/'locked'/c['project']/c['bug_id']; roots={}
            for st in STATES:
                sr=out/st;sr.mkdir();root=w/st;roots[st]=root;rec=reconstruct(c,cache,root,st,log);result['states'][st]=rec
                prior=p['prior']['states'][st];assert rec['reconstructed_index_tree']==prior['reconstructed_index_tree'] and rec['test_blobs']==prior['test_blobs']
                rec['setup_exit']=cmd(docker_args(root,meta,sr,image,True)+['python','/native/setup_final.py',c['project'],c['family'],c['python'],c['id']],sr/'setup.log',timeout=1200,check=False)
                if (sr/'SETUP.json').exists():rec['setup']=load(sr/'SETUP.json')
                rec['test_blobs_after']={x:git(root,'hash-object','--',x) if (root/x).is_file() else None for x in rec['test_blobs']};rec['tracked_after_setup']=tracked_hash(root);rec['tracked_matches_index']=cmd(['git','-C',root,'diff','--quiet','--exit-code'],log,check=False)==0
            a,b=(result['states'][st] for st in STATES)
            assert all(x['setup_exit']==0 and x.get('setup',{}).get('status')=='MATERIALIZED' and x['test_blobs']==x['test_blobs_after'] and x['tracked_matches_index'] for x in (a,b)),'historical setup or source identity unavailable'
            assert a['setup']['inventory_mode']==b['setup']['inventory_mode'] and inv(a['setup']['packages'])==inv(b['setup']['packages']),'paired dependency inventory differs'
            if p['recipe']=='REPLAY_MATERIALIZED':assert all(inv(result['states'][s]['setup']['packages'])==inv(p['prior']['states'][s]['setup']['packages']) for s in STATES),'replayed package inventory differs from qualification'
            result['environment_status']='MATERIALIZED_PAIRED';result['effective_commands']=p['commands'];result['pythonpath']=p['pythonpath'];dump(out/'PRE_EXECUTION_PLAN.json',result);result['pre_execution_plan_sha256']=digest(out/'PRE_EXECUTION_PLAN.json')
            # Both states are fully prepared and recorded before any target execution.
            for st in STATES:
                root=roots[st];sr=out/st;rec=result['states'][st]
                assert tracked_hash(root)==rec['tracked_after_setup'],'pre-execution source mutation'
                rec['measurement_exit']=cmd(docker_args(root,meta,sr,image,False)+['python','/native/measure.py',c['id'],st],sr/'measurement.log',timeout=7200,check=False)
                if (sr/'OBSERVATIONS.json').exists():obs+=load(sr/'OBSERVATIONS.json')
                rec['tracked_after_measurement']=tracked_hash(root)
                rec['inventory_stable']=all((sr/name).exists() and inv(load(sr/name))==inv(rec['setup']['packages']) for name in ('ENV_BEFORE.json','ENV_AFTER.json'))
                if rec['tracked_after_measurement']!=rec['tracked_after_setup'] or not rec['inventory_stable'] or rec['measurement_exit']!=0:
                    for o in obs:
                        if o['state']==st:o['status']='UNAVAILABLE';o['reason']='POST_EXECUTION_SOURCE_OR_ENVIRONMENT_INTEGRITY_FAILURE'
            result['observation_status']='ATTEMPTED'
    except Exception as e:
        result['reason']=str(e) or type(e).__name__
        if obs:
            for o in obs:o['status']='UNAVAILABLE';o['reason']='CASE_EXECUTION_INTEGRITY_FAILURE'
    seen={(o['state'],o['seed'],o['rep']):o for o in obs};assert len(seen)==len(obs)
    obs=[seen.get((s,k,r),{'state':s,'seed':k,'rep':r,'status':'UNAVAILABLE','evidence':[],'reason':result.get('reason','MISSING_NATIVE_RECEIPT')}) for s in STATES for k in SEEDS for r in range(REPS)]
    result['target_commands_attempted']=sum(len(o['evidence']) for o in obs);result['observations']=obs;result.update(cert(obs));dump(out/'CASE.json',result);print(c['id'],result['decision'],result['valid_observations'],flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--matrix',action='store_true');ap.add_argument('--case');ap.add_argument('--out',default='result');a=ap.parse_args();rows,ps=plan()
    if a.matrix:print(json.dumps({'include':[{'case':c['id'],'artifact':c['project']+'-'+c['bug_id']} for c in rows]}))
    elif a.case:
        c,p=next((c,p) for c,p in zip(rows,ps) if c['id']==a.case);run(c,p,pathlib.Path(a.out).resolve())
    else:print('FINAL_PLAN_LOCK_PASS',len(rows),len(rows)*24)
