import json,tempfile,unittest,subprocess,pathlib,contextlib,io
from Historical_Campaign import plan,complete,decisions,reconstruct,git,safe
from Measure_Historical_Targets import classify,good_context
from Collect_Historical_Results import collect
P=pathlib.Path
class ProtocolTests(unittest.TestCase):
    def setUp(self):self.p=plan();self.c=self.p['cases'][0];self.profile=self.p['profiles'][0]
    def test_frozen_selection(self):self.assertEqual(len(self.p['cases']),25);self.assertEqual(len(set(c['project'] for c in self.p['cases'])),13)
    def test_complete_empty(self):
        rows=complete(self.p,[],'NO_ARTIFACT');self.assertEqual(len(rows),24);self.assertEqual(decisions(self.p,rows)['decision'],'UNIDENTIFIABLE')
    def test_complete_support(self):
        rows=complete(self.p,[],'MISSING');rows=[dict(r,status='PASS' if r['state']=='fixed' else 'FAIL') for r in rows];self.assertEqual(decisions(self.p,rows)['decision'],'CERTIFIED')
    def test_mixed_and_partial(self):
        rows=complete(self.p,[],'MISSING');rows=[dict(r,status=('PASS' if r['state']=='fixed' else 'FAIL') if r['profile']=='baseline' else 'PASS' if r['state']=='buggy' and r['profile']=='timezone' else 'UNAVAILABLE') for r in rows];d=decisions(self.p,rows);self.assertFalse(d['mixed_witness']);self.assertEqual(d['partial_decision'],'REFUTED');self.assertEqual(d['decision'],'UNIDENTIFIABLE');rows=[dict(r,status='PASS') if r['profile']=='timezone' else r for r in rows];self.assertTrue(decisions(self.p,rows)['mixed_witness'])
    def test_duplicate_rejected(self):
        rows=complete(self.p,[],'MISSING');self.assertRaises(AssertionError,complete,self.p,rows+[rows[0]],'DUPLICATE')
    def receipt(self):
        c=dict(self.c,family='pytest',tests=['test_example.py']);ctx=dict(env={k:self.profile[k] for k in ('TZ','LC_ALL','PYTHONUTF8','PYTHONHASHSEED')},python=c['python'],encoding='UTF-8',tzname=['UTC','UTC']);subject=dict(path='/work/package/__init__.py',sha256='a'*64);node='test_example.py::test_target';rows=[dict(nodeid=node,when=k,outcome='passed',wasxfail=False,assertion=False,target_file='/work/test_example.py',context=ctx,subject=subject) for k in ('setup','call','teardown')];return c,dict(context=ctx,rows=rows),[node]
    def test_pytest_pass_fail(self):
        c,r,t=self.receipt();self.assertEqual(classify(r,0,c,self.profile,t,''),'PASS');r['rows'][1].update(outcome='failed',assertion=True);self.assertEqual(classify(r,1,c,self.profile,t,''),'FAIL');r['rows'][1]['assertion']=False;self.assertEqual(classify(r,1,c,self.profile,t,''),'UNAVAILABLE')
    def test_infrastructure_and_identity(self):
        c,r,t=self.receipt();self.assertEqual(classify(r,0,c,self.profile,t,'Temporary failure in name resolution'),'UNAVAILABLE');r['rows'][1]['subject']['path']='/work/env/lib/site-packages/wrong.py';self.assertEqual(classify(r,0,c,self.profile,t,''),'UNAVAILABLE')
    def test_context_mismatch(self):
        c,r,t=self.receipt();r['context']['encoding']='ascii';self.assertEqual(classify(r,0,c,self.profile,t,''),'UNAVAILABLE')
    def test_missing_case_denominator(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            d=P(t);(d/'inputs').mkdir();collect(d/'inputs',d/'out');s=json.loads((d/'out'/'Campaign_Summary.json').read_text());self.assertEqual(s['planned_observations'],600);self.assertEqual(s['observation_counts'],{'UNAVAILABLE':600});self.assertEqual(s['case_artifacts_present'],0)
    def test_reconstruct(self):
        with tempfile.TemporaryDirectory() as t:
            d=P(t);r=d/'repo';r.mkdir();log=d/'log';
            def g(*a):return subprocess.check_output(['git','-C',str(r),*a],text=True,stderr=subprocess.STDOUT).strip()
            g('init');g('config','user.name','Test Fixture');g('config','user.email','fixture@example.invalid');(r/'module.py').write_text('VALUE=0\n');(r/'test.py').write_text('old\n');g('add','.');g('commit','-m','old');buggy=g('rev-parse','HEAD');(r/'module.py').write_text('VALUE=1\n');(r/'test.py').write_text('fixed test\n');g('add','.');g('commit','-m','fixed');fixed=g('rev-parse','HEAD');c=dict(commits=dict(fixed=fixed,buggy=buggy),changed_paths=['module.py','test.py'],tests=['test.py'],test_blobs={'test.py':g('rev-parse',fixed+':test.py')});a=reconstruct(c,r,d/'a','buggy',log);b=reconstruct(c,r,d/'b','fixed',log);self.assertEqual(a['test_blobs'],b['test_blobs']);self.assertNotEqual(a['tree'],b['tree']);self.assertEqual((d/'a'/'module.py').read_text(),'VALUE=0\n');self.assertEqual((d/'b'/'module.py').read_text(),'VALUE=1\n')
if __name__=='__main__':unittest.main()
