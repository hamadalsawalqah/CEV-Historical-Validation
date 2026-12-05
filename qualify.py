"""Pre-outcome materialization only. No benchmark target command is run."""
import argparse, hashlib, json, os, pathlib, re, shutil, subprocess, tempfile, time
P=pathlib.Path(__file__).resolve().parent
LOCK='37d272063d31b00b8a41dac7db04ac08dca5a822ed3b248b06956a993459aa8b'
def digest(p): return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def load(p): return json.loads(pathlib.Path(p).read_text())
def dump(p,x): pathlib.Path(p).write_text(json.dumps(x,indent=2,sort_keys=True)+'\n')
def locked():
    s=P/'locked/SELECTION.json'; assert digest(s)==LOCK
    sel=load(s); rows=load(P/'locked/CASES.json'); assert len(rows)==51
    assert [x['id'] for x in rows]==[x['project']+'/'+x['bug_id'] for x in sel['selected']]
    for c in rows:
        d=P/'locked'/c['project']/c['bug_id']
        for f,h in c['metadata_sha256'].items(): assert digest(d/f)==h
        assert re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',c['repository'])
        assert re.fullmatch(r'3\.[678]\.\d+',c['python'])
        for st in c['states'].values(): assert re.fullmatch('[a-f0-9]{40}',st['commit']) and re.fullmatch('[a-f0-9]{40}',st['tree'])
    return rows

def cmd(args,log,cwd=None,timeout=600,check=True):
    with open(log,'ab') as f:
        f.write(('\n$ '+repr([str(x) for x in args])+'\n').encode()); f.flush()
        try: p=subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,timeout=timeout,env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'))
        except subprocess.TimeoutExpired: f.write(b'\nTIMEOUT\n'); return 124
        if check and p.returncode: raise RuntimeError('command failed: '+str(args[0])+' rc='+str(p.returncode))
        return p.returncode

def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args],text=True,env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',GIT_TERMINAL_PROMPT='0')).strip()

def safe(p):
    q=pathlib.PurePosixPath(p); assert p and not q.is_absolute() and '..' not in q.parts and '.git' not in q.parts
    return p

def reconstruct(c,cache,root,st,log):
    cmd(['git','clone','--no-checkout','--no-hardlinks',cache,root],log)
    cmd(['git','-C',root,'-c','core.autocrlf=false','checkout','--detach',c['states']['buggy']['commit']],log)
    fixed=c['states']['fixed']['commit']; tests=[safe(x) for x in c['info']['test_file'].split(';') if x]
    paths=set(tests)
    if st=='fixed':
        for x in c['changed_paths']:
            safe(x)
            # Upstream copies fixed-version files which exist, not deleted paths.
            if git(cache,'ls-tree',fixed,'--',x): paths.add(x)
    for x in sorted(paths):
        assert git(cache,'ls-tree',fixed,'--',x), 'missing fixed path '+x
        cmd(['git','-C',root,'restore','--source',fixed,'--staged','--worktree','--',x],log)
    for x in tests:
        expected=c['fixed_test_tree_entries'][x].split()[2]
        assert git(root,'hash-object','--',x)==expected,'test blob mismatch '+x
    # Index captures reconstructed tracked bytes before environment preparation.
    tree=git(root,'write-tree')
    return {'base_commit':git(root,'rev-parse','HEAD'),'reconstructed_index_tree':tree,'fixed_overlay_paths':sorted(paths),'test_blobs':{x:git(root,'hash-object','--',x) for x in tests}}

def qualify(c,out):
    out.mkdir(parents=True,exist_ok=False); log=out/'host.log'
    result={'id':c['id'],'selection_sha256':LOCK,'python_requested':c['python'],'native_family':c['family'],'target_executions':0,'status':'HOLD','states':{},'image':None}
    try:
        image='python:'+c['python']; rc=cmd(['docker','pull',image],log,timeout=420,check=False)
        if rc: raise RuntimeError('historical image pull failed')
        inspect=json.loads(subprocess.check_output(['docker','image','inspect',image],text=True))[0]; digests=inspect.get('RepoDigests') or []; assert digests,'image digest missing'; image=digests[0]; result['image']={'reference':image,'id':inspect['Id']}
        version=subprocess.check_output(['docker','run','--rm','--network','none',image,'python','-c','import platform; print(platform.python_version())'],text=True).strip(); assert version==c['python'],'historical interpreter mismatch'; result['python_verified']=version
        with tempfile.TemporaryDirectory(prefix='cev-hosted-') as t:
            w=pathlib.Path(t); cache=w/'objects'; cache.mkdir()
            cmd(['git','init',cache],log); cmd(['git','-C',cache,'remote','add','origin','https://github.com/'+c['repository']+'.git'],log)
            for st,rec in c['states'].items():
                cmd(['git','-C',cache,'fetch','--no-tags','--depth=1','origin',rec['commit']],log,timeout=300)
                assert git(cache,'rev-parse','FETCH_HEAD')==rec['commit']; assert git(cache,'rev-parse',rec['commit']+'^{tree}')==rec['tree']; cmd(['git','-C',cache,'update-ref','refs/heads/'+st,rec['commit']],log)
            for st in ('fixed','buggy'):
                sr=out/st; sr.mkdir(); root=w/st
                rec=reconstruct(c,cache,root,st,log); result['states'][st]=rec
                meta=P/'locked'/c['project']/c['bug_id']
                # Only public metadata, isolated work tree and result directory mounted; no credentials/socket.
                args=['docker','run','--rm','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','512','--memory','5g','--cpus','2','--user',str(os.getuid())+':'+str(os.getgid()),'-e','HOME=/work/.cev-home','-e','TZ=UTC','-e','LC_ALL=C.UTF-8','-v',str(root)+':/work','-v',str(meta)+':/metadata:ro','-v',str(P/'historical_setup.py')+':/adapter.py:ro','-v',str(sr.resolve())+':/result','-w','/work',image,'python','/adapter.py',c['project'],c['family'],c['python']]
                rec['setup_exit']=cmd(args,sr/'container.log',timeout=900,check=False)
                if (sr/'SETUP.json').exists(): rec['setup']=load(sr/'SETUP.json')
                # Check that declared target files were not rewritten during setup.
                rec['test_blobs_after']={x:git(root,'hash-object','--',x) if (root/x).is_file() else None for x in rec['test_blobs']}
                rec['test_bytes_preserved']=rec['test_blobs']==rec['test_blobs_after']
            a,b=result['states']['fixed'],result['states']['buggy']
            if all(x.get('setup_exit')==0 and x.get('test_bytes_preserved') and x.get('setup',{}).get('status')=='MATERIALIZED' for x in (a,b)):
                result['status']='MATERIALIZED_PENDING_REVIEW'; result['identical_package_inventory']=a['setup']['packages']==b['setup']['packages']
            else: result['reason']='one or both historical environments incomplete'
    except Exception as e: result['reason']=str(e)
    dump(out/'CASE.json',result); print(json.dumps(result,indent=2),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--matrix',action='store_true');ap.add_argument('--case');ap.add_argument('--out',default='result');a=ap.parse_args();rows=locked()
    if a.matrix: print(json.dumps({'include':[{'case':c['id'],'artifact':c['project']+'-'+c['bug_id']} for c in rows]}))
    elif a.case: qualify(next(c for c in rows if c['id']==a.case),pathlib.Path(a.out).resolve())
    else: print('LOCK_PASS',len(rows))
