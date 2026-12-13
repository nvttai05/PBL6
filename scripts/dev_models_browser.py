"""Headless browser acceptance of the dev web on isolated generated signals."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from dev_model_fixture import trial
from robonose_s3.comparison_models import ComparisonModels
from robonose_s3.rescnn64 import ResCNN64Predictor
from robonose_s3.web_server import RoboNoseWebServer


def main():
    run=ROOT/'runtime/ensemble_20261209/browser'/uuid.uuid4().hex[:10]
    root=run/'data';run.mkdir(parents=True)
    ids=[]
    for i,(folder,name) in enumerate((('query','Dương_query'),('tai','Tài_ref'),('phuc','Phúc_ref'))):
        folder=root/'trials'/folder;ids.append(trial(folder,i+1,wait=180))
        p=folder/'metadata.json';meta=json.loads(p.read_text());meta['name']=name
        p.write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    before={str(p):digest(p) for p in root.rglob('*') if p.is_file()}
    old=ResCNN64Predictor(ROOT/'models/rescnn64/20261119_053351_6b8717',[root])
    registry=ComparisonModels(ROOT/'configs/dev_comparison_models.json',[root],old)
    registry.config['ensemble_trace_root']=str((run/'traces').relative_to(ROOT))
    web=RoboNoseWebServer(None,root,port=0,predictor=old,comparison_models=registry,idle_snapshot={'mode':'SIMULATED'})
    try:
        address=web.start()
        env=dict(os.environ,DEV_MODELS_URL=address,DEV_MODELS_OUTPUT=str(run),DEV_MODELS_IDS=json.dumps(ids))
        result=subprocess.run([str(ROOT/'runtime/product/tools/node-v26.14.0-win-x64/node.exe'),
            str(ROOT/'scripts/dev_models_browser.cjs')],cwd=ROOT,env=env)
        assert all(Path(p).is_file() and digest(Path(p))==h for p,h in before.items()),'Fixture mutated'
        print('Browser evidence:',run)
        return result.returncode
    finally:web.stop()


if __name__=='__main__':raise SystemExit(main())
