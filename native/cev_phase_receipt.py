# Loaded only by the native pytest process. No test assertions or source code are modified.
import os,json,atexit
rows=[]
def pytest_runtest_logreport(report):
    rows.append({'nodeid':report.nodeid,'when':report.when,'outcome':report.outcome,'wasxfail':bool(getattr(report,'wasxfail',False))})
@atexit.register
def write():
    with open(os.environ['CEV_PHASE_RECEIPT'],'w') as f:
        json.dump({'hashseed':os.environ.get('PYTHONHASHSEED'),'rows':rows},f)
