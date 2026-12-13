"""Desktop-only acceptance server, generated signals, no COM or acquisition."""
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
    output=ROOT/'runtime/multi_pipeline_20261213/browser'/uuid.uuid4().hex[:10]
    root=output/'data';output.mkdir(parents=True)
    ids=[trial(root/'trials'/name,i+1,wait=180) for i,name in enumerate(('query','Tai_ref','Phuc_ref','Son_ref'))]
    before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
    old=ResCNN64Predictor(ROOT/'models/rescnn64/20261119_053351_6b8717',[root])
    registry=ComparisonModels(ROOT/'configs/dev_comparison_models.json',[root],old)
    registry.config['ensemble_trace_root']=str((output/'traces').relative_to(ROOT))
    web=RoboNoseWebServer(None,root,port=0,predictor=old,comparison_models=registry,idle_snapshot={'mode':'SIMULATED'})
    try:
        address=web.start()
        env=dict(os.environ,MULTI_URL=address,MULTI_OUTPUT=str(output),MULTI_IDS=json.dumps(ids))
        child=subprocess.run([str(ROOT/'runtime/product/tools/node-v26.14.0-win-x64/node.exe'),
                              str(ROOT/'scripts/multi_pipeline_browser.cjs')],cwd=ROOT,env=env)
        assert all(hashlib.sha256(p.read_bytes()).hexdigest()==h for p,h in before.items())
        print('Desktop evidence:',output)
        return child.returncode
    finally:web.stop()


if __name__=='__main__':raise SystemExit(main())
