"""Recompute scope decisions from retained receipt/log hashes, not reported counts.
Run from repository or package's verified plan: python native/verify_return.py RETURN.zip."""
import collections,hashlib,io,json,pathlib,sys,zipfile
from measure import classify_pytest,classify_unittest,combine
P=pathlib.Path(__file__).resolve().parent
H=lambda b:hashlib.sha256(b).hexdigest()
plan=json.loads((P/'PLAN.json').read_text());plans={c['id']:c for c in plan['cases']}; lock=plan['selection_sha256'];ph=H((P/'PLAN.json').read_bytes());seeds=plan['seeds'];states=('fixed','buggy');expected={(s,k,r) for s in states for k in seeds for r in range(3)}
def decide(vals):return 'REFUTED' if 'COUNTEREVIDENCE' in vals else 'UNIDENTIFIABLE' if 'UNAVAILABLE' in vals else 'CERTIFIED'
def missing(id):return {'id':id,'decision':'UNIDENTIFIABLE','valid_observations':0,'mixed_witness':False,'anchor_mismatch':False,'anchor_supported':False,'anchor_supported_broad_refuted':False,'fully_observed':False,'overlap':plans[id]['overlap'],'recipe':plans[id]['recipe'],'target_commands_attempted':0}
def verify(path):
    rows={};z=zipfile.ZipFile(path);assert z.testzip() is None;summary=json.loads(z.read('RETURN_SUMMARY.json'));assert summary['selection_sha256']==lock and summary['stage']=='NATIVE_EXECUTION';
    for r in summary['artifact_receipts']:
        if r['status']!='DOWNLOADED':continue
        data=z.read('artifacts/'+r['file']);assert H(data)==r['sha256'];a=zipfile.ZipFile(io.BytesIO(data));assert a.testzip() is None
        if 'CASE.json' not in a.namelist():continue
        c=json.loads(a.read('CASE.json'));id=c['id'];p=plans[id];assert id not in rows and c['selection_sha256']==lock and c['plan_sha256']==ph and c['recipe']==p['recipe'] and c['overlap']==p['overlap'];assert r['name']=='native-'+id.replace('/','-');assert len(c['observations'])==24 and {(o['state'],o['seed'],o['rep']) for o in c['observations']}==expected
        paired=c['environment_status']=='MATERIALIZED_PAIRED';valid={};attempts=0
        if paired:
            assert H(a.read('PRE_EXECUTION_PLAN.json'))==c['pre_execution_plan_sha256'];pre=json.loads(a.read('PRE_EXECUTION_PLAN.json'));assert pre['effective_commands']==p['commands'] and pre['pythonpath']==p['pythonpath'];assert c['image']==p['prior']['image'] and c['python']==p['prior']['python_requested'];assert pre['states']['fixed']['setup']['packages']==c['states']['fixed']['setup']['packages']
            for st in states:
                v=c['states'][st];assert v['reconstructed_index_tree']==p['prior']['states'][st]['reconstructed_index_tree'] and v['test_blobs']==p['prior']['states'][st]['test_blobs'] and v['test_blobs_after']==v['test_blobs'] and v['tracked_matches_index']
        for o in c['observations']:
            st,k,rep=o['state'],o['seed'],o['rep'];es=[];attempts+=len(o['evidence']);assert not o['evidence'] or paired
            if o['evidence']:assert [e['command'] for e in o['evidence']]==p['commands']
            for e in o['evidence']:
                assert H(a.read(st+'/'+e['log']))==e['log_sha256'];status='UNAVAILABLE'
                if e['receipt']:
                    raw=a.read(st+'/'+e['receipt']);assert H(raw)==e['receipt_sha256']
                    d=json.loads(raw);status=classify_pytest(d,e['exit'],k,[x for x in e['command'] if '::' in x]) if p['family']=='pytest' else classify_unittest(d,e['exit'],k,e['command'][0]);assert status==e['status']
                es.append(status)
            v=combine(es);state=c['states'].get(st,{})
            if not paired or not state.get('inventory_stable') or state.get('measurement_exit')!=0 or state.get('tracked_after_measurement')!=state.get('tracked_after_setup') or o.get('reason')=='CASE_EXECUTION_INTEGRITY_FAILURE':v='UNAVAILABLE'
            assert v==o['status'],(id,st,k,rep,v,o['status']);valid[st,k,rep]=v
        partitions={};cells={}
        for k in seeds:
            cs={}
            for st in states:
                vs={valid[st,k,j] for j in range(3)};cs[st]=vs.pop() if len(vs)==1 else 'UNAVAILABLE'
            cells[str(k)]=cs;f,b=cs['fixed'],cs['buggy'];partitions[str(k)]='UNAVAILABLE' if 'UNAVAILABLE' in (f,b) else 'SUPPORT' if (f,b)==('PASS','FAIL') else 'COUNTEREVIDENCE'
        dec=decide(partitions.values());mix='SUPPORT' in partitions.values() and 'COUNTEREVIDENCE' in partitions.values();v=sum(s!='UNAVAILABLE' for s in valid.values());assert cells==c['cells'] and partitions==c['partition'] and dec==c['decision'] and mix==c['mixed_witness'] and v==c['valid_observations'] and attempts==c['target_commands_attempted']
        rows[id]={'id':id,'decision':dec,'valid_observations':v,'mixed_witness':mix,'anchor_mismatch':decide([partitions['0']])!=dec,'anchor_supported':partitions['0']=='SUPPORT','anchor_supported_broad_refuted':partitions['0']=='SUPPORT' and dec=='REFUTED','fully_observed':'UNAVAILABLE' not in partitions.values(),'overlap':p['overlap'],'recipe':p['recipe'],'target_commands_attempted':attempts}
    recovered=len(rows);rows=[rows.get(id,missing(id)) for id in plans];
    def agg(r):return {'denominator':len(r),'planned_observations':len(r)*24,'valid_observations':sum(x['valid_observations'] for x in r),'target_commands_attempted':sum(x['target_commands_attempted'] for x in r),'classification':dict(collections.Counter(x['decision'] for x in r)),'fully_observed_cases':sum(x['fully_observed'] for x in r),'mixed_witnesses':sum(x['mixed_witness'] for x in r),'anchor_mismatches':sum(x['anchor_mismatch'] for x in r),'anchor_supported':sum(x['anchor_supported'] for x in r),'anchor_supported_broad_refuted':sum(x['anchor_supported_broad_refuted'] for x in r)}
    return {'verified_case_artifacts':recovered,'all':agg(rows),'bounded_no_repository_overlap':agg([x for x in rows if x['overlap']=='BOUNDED_NO_REPOSITORY_MATCH']),'replay_materialized':agg([x for x in rows if x['recipe']=='REPLAY_MATERIALIZED']),'cases':rows}
if __name__=='__main__':print(json.dumps(verify(sys.argv[1]),indent=2))
