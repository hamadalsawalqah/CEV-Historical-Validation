import pathlib, tempfile, subprocess, sys, json
from qualify import locked, git, reconstruct, safe
assert len(locked())==51
with tempfile.TemporaryDirectory() as tmp:
    p=pathlib.Path(tmp); r=p/'repo'; r.mkdir(); log=p/'test.log'
    def g(*a): return subprocess.check_output(['git','-C',str(r),*a],text=True).strip()
    g('init','-b','main');g('config','user.email','fixture@example.invalid');g('config','user.name','Fixture')
    (r/'module.py').write_text('VALUE=0\n'); (r/'test.py').write_text('old test\n');g('add','.');g('commit','-m','buggy'); buggy=g('rev-parse','HEAD')
    (r/'module.py').write_text('VALUE=1\n'); (r/'test.py').write_text('fixed test\n');g('add','.');g('commit','-m','fixed'); fixed=g('rev-parse','HEAD')
    c={'states':{'buggy':{'commit':buggy},'fixed':{'commit':fixed}},'info':{'test_file':'test.py'},'changed_paths':['module.py','test.py'],'fixed_test_tree_entries':{'test.py':g('ls-tree',fixed,'--','test.py')}}
    a=reconstruct(c,r,p/'a','buggy',log);b=reconstruct(c,r,p/'b','fixed',log)
    assert (p/'a/module.py').read_text()=='VALUE=0\n';assert (p/'b/module.py').read_text()=='VALUE=1\n'
    assert a['test_blobs']==b['test_blobs'];assert a['reconstructed_index_tree']!=b['reconstructed_index_tree'];assert a['base_commit']==b['base_commit']==buggy
    for bad in ['../x','/x','.git/config']:
        try:safe(bad)
        except AssertionError:pass
        else:raise AssertionError(bad)
print('LOCK_PASS=51; RECONSTRUCTION_FIXTURE_PASS=1; PATH_REJECTION_PASS=3')
