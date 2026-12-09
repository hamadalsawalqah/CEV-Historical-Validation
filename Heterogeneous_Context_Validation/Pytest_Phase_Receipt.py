"""Capture exact target call phases and explicit assertion failures."""
import os,json,atexit,pytest,inspect
from Target_Context import probe,subject
from _pytest.outcomes import Failed
rows=[]
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item,call):
    result=yield;report=result.get_result();exc=call.excinfo;typ=exc.type if exc else None
    try:f=inspect.getsourcefile(item.obj)
    except Exception:f=None
    rows.append(dict(nodeid=report.nodeid,when=report.when,outcome=report.outcome,wasxfail=bool(getattr(report,'wasxfail',False)),assertion=bool(typ and issubclass(typ,(AssertionError,Failed))),exception=typ.__name__ if typ else None,target_file=os.path.realpath(f) if f else None,context=probe() if report.when=='call' else None,subject=subject() if report.when=='call' else None))
@atexit.register
def write():
    with open(os.environ['CEV_PHASE_RECEIPT'],'w') as f:json.dump({'rows':rows,'context':probe(),'subject':subject()},f)
