"""Conservative instrumentation of native `python -m unittest -q <dotted id>`.
Python 3.6+ compatible. Only witnessed assertion failure inside the selected
method is FAIL; import/setup/teardown/error/skip/xfail are UNAVAILABLE.
Records the selected method identity, process context and loaded subject file.
"""
import json, os, sys, unittest
class ReceiptResult(unittest.TextTestResult):
    def __init__(self,*a,**k):
        super(ReceiptResult,self).__init__(*a,**k);self.events=[]
    def startTest(self,test):
        super(ReceiptResult,self).startTest(test);self.events.append([test.id(),'start'])
    def stopTest(self,test):
        super(ReceiptResult,self).stopTest(test);self.events.append([test.id(),'stop'])
    def addSuccess(self,test):
        super(ReceiptResult,self).addSuccess(test);self.events.append([test.id(),'pass'])
    def addFailure(self,test,err):
        super(ReceiptResult,self).addFailure(test,err)
        method=getattr(test,getattr(test,'_testMethodName',''),None);code=getattr(method,'__code__',None);tb=err[2];seen=False
        while tb:
            seen=seen or (code is not None and tb.tb_frame.f_code is code);tb=tb.tb_next
        self.events.append([test.id(),'call_assertion' if seen else 'unavailable_failure'])
    def addError(self,test,err):
        super(ReceiptResult,self).addError(test,err);self.events.append([test.id(),'error'])
    def addSkip(self,test,reason):
        super(ReceiptResult,self).addSkip(test,reason);self.events.append([test.id(),'skip'])
    def addExpectedFailure(self,test,err):
        super(ReceiptResult,self).addExpectedFailure(test,err);self.events.append([test.id(),'expected_failure'])
    def addUnexpectedSuccess(self,test):
        super(ReceiptResult,self).addUnexpectedSuccess(test);self.events.append([test.id(),'unexpected_success'])
    def addSubTest(self,test,subtest,err):
        super(ReceiptResult,self).addSubTest(test,subtest,err)
        if err is not None:self.events.append([test.id(),'subtest_failure_unavailable'])
def classify(events,target):
    if events==[[target,'start'],[target,'pass'],[target,'stop']]:return 'PASS'
    if events==[[target,'start'],[target,'call_assertion'],[target,'stop']]:return 'FAIL'
    return 'UNAVAILABLE'
def main():
    target=sys.argv[1];receipt=sys.argv[2];sys.path.insert(0,os.getcwd());loader=unittest.TestLoader();suite=loader.loadTestsFromName(target)
    import inspect
    def flatten(s):
        for t in s:
            if isinstance(t,unittest.TestSuite):
                for x in flatten(t):yield x
            else:yield t
    members=list(flatten(suite));files=[os.path.realpath(inspect.getsourcefile(getattr(t,t._testMethodName))) for t in members if t.id()==target]
    result=unittest.TextTestRunner(verbosity=0,resultclass=ReceiptResult).run(suite)
    status=classify(result.events,target) if not loader.errors else 'UNAVAILABLE'
    with open(receipt,'w') as f:json.dump({'target':target,'hashseed':os.environ.get('PYTHONHASHSEED'),'events':result.events,'loader_errors':loader.errors,'status':status,'target_files':files,'context':__import__('Target_Context').probe(),'subject':__import__('Target_Context').subject()},f,indent=2)
    return 0 if result.wasSuccessful() else 1
if __name__=='__main__':sys.exit(main())
