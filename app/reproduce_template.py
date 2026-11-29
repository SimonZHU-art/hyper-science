"""Standalone exported research reproduction. Reads no app DB or credentials."""
import hashlib
import json
from pathlib import Path
import re
import sys

root=Path(__file__).resolve().parent
manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
for name,expected in manifest['sha256'].items():
    path=(root/name).resolve()
    if not path.is_relative_to(root):raise ValueError('manifest path escapes the research package')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('content hash mismatch: '+name)
asset=json.loads((root/'research.json').read_text(encoding='utf-8'))
plan={k:v for k,v in asset['plan'].items() if k not in ('id','sha256')}
dataset_id=plan['dataset_id']
if not re.fullmatch(r'[a-f0-9]{32}',dataset_id):raise ValueError('invalid dataset reference')
raw=(root/'sources'/f'{dataset_id}.csv').read_bytes()
if hashlib.sha256(raw).hexdigest()!=plan['dataset_hash']:raise ValueError('dataset does not match frozen plan')
sys.path.insert(0,str(root/'code'))
from app.validation import parse_dataset,compute_validation

result=compute_validation({'plan':plan,'plan_hash':asset['plan']['sha256'],
    'rows':parse_dataset(raw.decode('utf-8-sig')),'dataset_hash':plan['dataset_hash'],'data_nature':plan['data_nature']})
original=asset['run']['result']
assert result['outcome']==original['outcome'],'model outcome differs from original run'
for key in ('candidate_rmse','baseline_rmse','relative_rmse'):
    assert abs(result['metrics'][key]-original['metrics'][key])<=1e-8*max(1,abs(original['metrics'][key])),key+' differs'
out=root/'reproduced-result.json'
if out.exists():raise FileExistsError('reproduced-result.json already exists; preserve or rename it before another run')
out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'reproduced':True,'outcome':result['outcome'],'metrics':result['metrics'],'scientific_status':result['scientific_status']},ensure_ascii=False))
