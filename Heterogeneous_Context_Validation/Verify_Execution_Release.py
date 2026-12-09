"""Verify the sealed executable files and frozen cohort before any target run."""
import json,pathlib,hashlib
from Historical_Campaign import plan, environment_recipes
P=pathlib.Path(__file__).resolve().parent
m=json.loads((P/'Execution_Manifest.json').read_text());assert m['schema']=='CEV historical execution manifest 1';assert len(m['files'])==len(set(m['files']))
for name,h in m['files'].items():
    p=P/name;assert p.resolve().is_relative_to(P) and p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==h,name
x=plan();environment_recipes(x);print('EXECUTION_RELEASE_VERIFIED',len(m['files']), 'FILES;',len(x['cases']),'CASES;',len(x['cases'])*2*len(x['profiles'])*x['repetitions'],'POSITIONS')
