"""Re-derive reported states from retained phase receipts, preserving missing cases."""
import argparse,collections,csv,json,pathlib
from Historical_Campaign import plan,load,dump,digest,complete,decisions,inventory,ROOT,environment_recipes
from Measure_Historical_Targets import classify
P=pathlib.Path

def inspect_case(p,c,r,base):
    assert r['id']==c['id'] and r['commits']==c['commits'] and r['plan_sha256']==digest(ROOT/'Frozen_Historical_Plan.json')
    obs=complete(p,r['observations'],'MISSING_POSITION');out=[]
    if not any(x['status']!='UNAVAILABLE' for x in obs):return obs
    recipe=environment_recipes(p)[c['id']];assert r['environment_recipe']==recipe and r['environment_recipe_sha256']==digest(ROOT/'Environment_Recipes.json')
    if recipe['prior_case'] is not None:assert r['image']==dict(reference=recipe['image'],id=recipe['image_id'])
    pre=base/'Pre_Execution_Plan.json';assert digest(pre)==r['pre_execution_plan_sha256'];a=load(pre);assert a['id']==c['id'] and a['commits']==c['commits'] and a['plan_sha256']==r['plan_sha256']
    assert a['environment_recipe']==recipe and a['environment_recipe_sha256']==r['environment_recipe_sha256'] and a['image']==r['image']
    assert a['states']['fixed']['tree']!=a['states']['buggy']['tree'] and a['states']['fixed']['test_blobs']==a['states']['buggy']['test_blobs']==a['test_blobs']
    assert inventory(a['states']['fixed']['setup']['packages'])==inventory(a['states']['buggy']['setup']['packages'])
    for state in p['states']:
        sr=r['states'][state];assert sr['setup']['environment_recipe']==recipe and a['states'][state]['setup']['environment_recipe']==recipe;assert sr['tracked']==a['states'][state]['tracked'];assert sr['tree']==a['states'][state]['tree'];assert sr['test_blobs']==a['states'][state]['test_blobs']
        if any(x['status']!='UNAVAILABLE' for x in obs if x['state']==state):
            assert sr['measurement_exit']==0 and sr['tracked_after']==sr['tracked']
            assert all(inventory(load(base/state/n))==inventory(sr['setup']['packages']) for n in ('Environment_Before.json','Environment_After.json'))
    for o in obs:
        if o['status']=='UNAVAILABLE':out.append(o);continue
        profile=next(x for x in p['profiles'] if x['id']==o['profile']);states=[];assert len(o['evidence'])==len(c['commands'])
        for idx,e in enumerate(o['evidence']):
            assert e['command']==c['commands'][idx]
            directory=base/o['state'];expected='%s_round_%d_command_%d'%(o['profile'],o['rep'],idx);assert e['receipt']==expected+'.json' and e['log']==expected+'.log';receipt=directory/e['receipt'];log=directory/e['log'];assert digest(receipt)==e['receipt_sha256'] and digest(log)==e['log_sha256'];value=classify(load(receipt),e['exit'],c,profile,e['command'],log.read_text(errors='replace'));assert value==e['status'];states.append(value)
        v='UNAVAILABLE' if 'UNAVAILABLE' in states else 'FAIL' if 'FAIL' in states else 'PASS';assert v==o['status'];out.append(o)
    return out

def collect(source,out):
    p=plan();out.mkdir(parents=True,exist_ok=True);found={};invalid=[]
    for path in source.rglob('Case_Result.json'):
        try:r=load(path);id=r['id'];found.setdefault(id,[]).append((r,path.parent))
        except Exception as e:invalid.append(dict(file=str(path.relative_to(source)),reason=str(e)))
    results=[];allobs=[]
    for c in p['cases']:
        entries=found.get(c['id'],[]);reason=None
        if len(entries)!=1:reason='DUPLICATE_CASE_ARTIFACT' if entries else 'MISSING_CASE_ARTIFACT';obs=complete(p,[],reason)
        else:
            r,base=entries[0]
            try:obs=inspect_case(p,c,r,base);reason=r.get('reason')
            except Exception as e:reason='ARTIFACT_VERIFICATION_FAILED: '+repr(e);obs=complete(p,[],reason)
        summary=decisions(p,obs);results.append(dict(id=c['id'],project=c['project'],artifact_count=len(entries),reason=reason,**summary));allobs.extend(dict(case=c['id'],**o) for o in obs)
    expected={c['id'] for c in p['cases']};extra=sorted(set(found)-expected);status=collections.Counter(o['status'] for o in allobs);parts=collections.Counter(v for r in results for v in r['partition'].values());qualified=[r for r in results if r['baseline_support']];witness=[r for r in results if r['mixed_witness']]
    summary=dict(frozen_cases=len(results),projects=len(set(r['project'] for r in results)),planned_observations=len(allobs),case_artifacts_present=sum(r['artifact_count']==1 for r in results),observation_counts=dict(status),local_partition_counts=dict(parts),scope_decisions=dict(collections.Counter(r['decision'] for r in results)),partial_scope_decisions=dict(collections.Counter(r['partial_decision'] for r in results)),baseline_supported_cases=len(qualified),mixed_support_counterevidence_cases=len(witness),mixed_witness_ids=[r['id'] for r in witness],baseline_supported_with_counterevidence=sum(r['mixed_witness'] for r in qualified),unexpected_artifact_ids=extra,malformed_artifacts=invalid,profile_counts={k['id']:dict(collections.Counter(r['partition'][k['id']] for r in results)) for k in p['profiles']},project_counts={pr:dict(cases=sum(r['project']==pr for r in results),valid_observations=sum(r['valid_observations'] for r in results if r['project']==pr),mixed_witnesses=sum(r['mixed_witness'] for r in results if r['project']==pr)) for pr in sorted(set(r['project'] for r in results))})
    dump(out/'Campaign_Summary.json',summary);dump(out/'Case_Decisions.json',results);dump(out/'All_Observation_Positions.json',allobs)
    with (out/'Case_Decisions.csv').open('w',newline='') as f:
        cols=['id','project','artifact_count','reason','valid_observations','baseline_support','mixed_witness','decision','partial_decision']+[k['id'] for k in p['profiles']];w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
        for r in results:w.writerow({k:r.get(k,r['partition'].get(k)) for k in cols})
    print(json.dumps(summary,indent=2))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--input',required=True);a.add_argument('--output',required=True);v=a.parse_args();collect(P(v.input),P(v.output))
