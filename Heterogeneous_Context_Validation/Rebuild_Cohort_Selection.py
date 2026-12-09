from pathlib import Path
import zipfile,json,hashlib,re,shlex,collections
import argparse
a=argparse.ArgumentParser();a.add_argument('--metadata-directory',required=True);a.add_argument('--output',required=True);args=a.parse_args();P=Path(args.metadata_directory);D=Path(args.output);D.mkdir(parents=True,exist_ok=False);H=lambda b:hashlib.sha256(b).hexdigest();Z=zipfile.ZipFile(P/'BugsInPy_Metadata.zip');prior=(P/'SELECTION.json').read_bytes();assert H(prior)=='37d272063d31b00b8a41dac7db04ac08dca5a822ed3b248b06956a993459aa8b';s=json.loads(prior);old={(x['project'],str(x['bug_id'])) for x in s['selected']};assert len(old)==51 and len(s['eligible'])==501
profiles=[{'id':'baseline','TZ':'UTC','LC_ALL':'C.UTF-8','PYTHONUTF8':'1','PYTHONHASHSEED':'0'},{'id':'timezone','TZ':'America/Los_Angeles','LC_ALL':'C.UTF-8','PYTHONUTF8':'1','PYTHONHASHSEED':'0'},{'id':'encoding','TZ':'UTC','LC_ALL':'C','PYTHONUTF8':'0','PYTHONHASHSEED':'0'},{'id':'hashseed','TZ':'UTC','LC_ALL':'C.UTF-8','PYTHONUTF8':'1','PYTHONHASHSEED':'42'}]
def save(p,x):p.write_text(json.dumps(x,indent=2,sort_keys=True)+'\n')
def kv(b):return dict(re.findall(r'^\s*([\w]+)\s*=\s*"([^"\n]*)"',b.decode('utf-8-sig'),re.M))
def safe(p):return p and not p.startswith('/') and all(x not in ('..','.git','') for x in p.split('/')) and re.fullmatch(r'[\w./+-]+',p)
frame=[];candidates=[];verified=0
for c in s['eligible']:
 pr,b=c['project'],str(c['bug_id']);base='projects/'+pr+'/bugs/'+b+'/';id=pr+'/'+b
 for n,h in c['metadata_hashes'].items():assert H(Z.read(n.replace('\\','/')))==h;verified+=1
 row=dict(id=id,project=pr,bug_id=b,rank=H(('CEV-heterogeneous-heldout-2026-12-09|'+id).encode()),eligible=False)
 if (pr,b) in old:row['reason']='prior_cohort_excluded';frame.append(row);continue
 info=kv(Z.read(base+'bug.info'));proj=kv(Z.read('projects/'+pr+'/project.info'));url=proj.get('github_url','').rstrip('/');tests=info.get('test_file','').split(';');python=info.get('python_version','');commits={k:info.get(k+'_commit_id','') for k in ['fixed','buggy']};pp=[x for x in info.get('pythonpath','').split(';') if x];commands=[];families=set();why=None
 if not re.fullmatch(r'https://github.com/[\w.-]+/[\w.-]+',url) or not re.fullmatch(r'3\.[678]\.\d+',python) or not all(re.fullmatch('[0-9a-f]{40}',x) for x in commits.values()) or len(set(commits.values()))!=2 or not all(safe(x) for x in tests+pp):why='source_metadata_not_qualified'
 if not why:
  for line in Z.read(base+'run_test.sh').decode('utf-8-sig').splitlines():
   if not line.strip():continue
   try:a=shlex.split(line)
   except ValueError:why='unsupported_command';break
   if a[:1] in (['pytest'],['py.test']):family='pytest';targets=a[1:]
   elif a[:3] in (['python','-m','pytest'],['python3','-m','pytest']):family='pytest';targets=a[3:]
   elif a[:4] in (['python','-m','unittest','-q'],['python3','-m','unittest','-q']):family='unittest';targets=a[4:]
   else:why='unsupported_command';break
   if family=='pytest':valid=targets and all(re.fullmatch(r'[\w./+-]+(?:::[\w]+)+',t) and t.split('::')[0] in tests for t in targets)
   else:valid=len(targets)==1 and re.fullmatch(r'[\w]+(?:\.[\w]+){2,}',targets[0])
   if not valid:why='non_exact_target_or_unsupported_arguments';break
   commands.append(targets);families.add(family)
  if not why and (len(families)!=1 or not commands):why='mixed_or_empty_commands'
 if why:row['reason']=why
 else:
  row['eligible']=True;row['reason']='eligible';files={n:H(Z.read(base+n)) for n in ['bug.info','run_test.sh','requirements.txt','setup.sh'] if base+n in Z.namelist()};
  if 'requirements.txt' not in files:row['eligible']=False;row['reason']='missing_requirements'
  else:candidates.append(dict(**{k:row[k] for k in ('id','project','bug_id','rank')},repository=url.split('github.com/')[1],python=python,commits=commits,tests=tests,pythonpath=pp,family=next(iter(families)),commands=commands,metadata_sha256=files,project_info_sha256=H(Z.read('projects/'+pr+'/project.info'))))
 frame.append(row)
selected=[r for p in sorted(set(x['project'] for x in candidates)) for r in sorted((x for x in candidates if x['project']==p),key=lambda x:x['rank'])[:2]]
for r in selected:
 base='projects/'+r['project']+'/bugs/'+r['bug_id']+'/';d=D/'Metadata'/r['project']/r['bug_id'];d.mkdir(parents=True,exist_ok=True)
 for n,h in r['metadata_sha256'].items():(d/n).write_bytes(Z.read(base+n))
 (d/'project.info').write_bytes(Z.read('projects/'+r['project']+'/project.info'))
plan=dict(benchmark_commit=s['benchmark_commit'],prior_selection_sha256=H(prior),metadata_archive_sha256=H((P/'BugsInPy_Metadata.zip').read_bytes()),frame_rows=501,metadata_bindings_verified=verified,prior_cases_excluded=51,eligible_holdout=len(candidates),selection_rule='Exclude all 51 prior cases; require full Git identities, safe target paths, recorded historical Python, exact directly instrumentable pytest selectors or single unittest method commands. Select the two lowest SHA-256 ranks per project without execution outcomes. No replacement or repair after outcomes.',cases=selected,profiles=profiles,repetitions=3,states=['fixed','buggy'],measurement_timeout_seconds=120,setup_policy='One historical setup attempt per source state, matching historical Python image and dependency inventories; no replacement after outcome; network disabled for target observations; source and test identities checked before/after; explicit assertion failures only; unsupported/missing/non-target evidence unavailable.',claim='For every requested context, the fixed state passes and buggy state fails the fixed-version upstream target in all three repetitions.',primary_endpoint='At least one supporting and one contradicting context under unanimous local source-state aggregation. Separate baseline-qualified cases; report full frozen denominator, unavailable contexts, decision partition; no population or stochastic inference.',secondary_endpoints=['Universal scope decision','Context-specific contrasts','Paired valid-coverage and technical failure reasons','Profile-wise disagreement with baseline','Strict vs partial logical refutation'])
save(D/'Selection_Frame.json',frame);plan['selection_frame_sha256']=H((D/'Selection_Frame.json').read_bytes());save(D/'Frozen_Historical_Plan.json',plan);(D/'Prior_Selection.json').write_bytes(prior);(D/'Frozen_Historical_Plan.sha256').write_text(H((D/'Frozen_Historical_Plan.json').read_bytes())+'\n');print('verified',verified,'eligible',len(candidates),'selected',len(selected),'projects',len(set(x['project'] for x in selected)),'planned',len(selected)*24);print([x['id'] for x in selected]);print(collections.Counter(x['reason'] for x in frame))
