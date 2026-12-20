"""Separate Product data boundary; shares pure math, never dev HTTP/registry."""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import sys

from product.ai_extensions.legacy_models.runtime import LegacyRuntime, SampleUnavailable, ROOT, digest


class GalleryRuntime(LegacyRuntime):
    def __init__(self, model_dir, data_root, threads=1):
        super().__init__(model_dir,threads)
        self.data_root=Path(data_root).resolve();self.gallery_cache=OrderedDict()
        self.version='gallery_z_bme.product.reconstructed.v1'
        self.gallery_models={}
        try:
            import torch
            bundle=ROOT/'BAN_GIAO_ROBONOSE_3_MODELS'
            manifest=json.loads(Path(__file__).with_name('manifest.json').read_text(encoding='utf-8'))
            for filename,expected in manifest['files'].items():
                if digest(ROOT/filename)!=expected:raise ValueError('Gallery artifact changed')
            sys.path.insert(0,str(bundle))
            from predict import TrialModel
            import predict
            if Path(predict.__file__).resolve()!=bundle/'predict.py':raise ValueError('Import collision')
            self.gallery_models={name:TrialModel(name) for name in ('v3','v4','features36')}
            self.pipeline_fingerprint=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
            self.version+=':'+self.pipeline_fingerprint[:16]
            self.gallery_manifest=manifest
            for task in ('REFERENCE','IDENTIFICATION'):
                self.statuses[task]={**self._status(self.version,'gallery_z_bme.unfiltered.fronts.v1',False),
                    'pipeline_fingerprint':self.pipeline_fingerprint,'experimental':True,
                    'runtime_provenance':'USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY'}
        except Exception as exc:
            for task in ('REFERENCE','IDENTIFICATION'):self.statuses[task]=self._missing(type(exc).__name__)
        self.statuses['VERIFICATION']={'status':'UNAVAILABLE','reason':'FUNCTION_REMOVED','synthetic':False}

    def _represent(self,sample):
        import torch
        raw=Path(sample['raw_path']).resolve(strict=True)
        meta=raw.with_name('metadata.json').resolve(strict=True)
        if not raw.is_relative_to(self.data_root) or not meta.is_relative_to(self.data_root):
            raise SampleUnavailable('SAMPLE_OUTSIDE_PRODUCT_ROOT')
        self._check(sample)
        hashes=(digest(raw),digest(meta));key=(hashes,self.pipeline_fingerprint)
        if key in self.gallery_cache:
            self.gallery_cache.move_to_end(key);return self.gallery_cache[key]
        values={};infos={}
        for name,model in self.gallery_models.items():
            arrays,info=model.preprocessor.prepare(raw.parent)
            values[name]=model.encode_prepared(arrays)
            infos[name]={'baseline_reference':info['baseline_reference'],'warnings':info['warnings']}
            if name=='features36':
                eligible=info['baseline_reference']=='median_30_seconds_before_exposure'
                values['near_valid']=eligible
                if eligible:
                    with torch.inference_mode():values['near_cnn']=self.gallery_models['v3'].cnn.encode(torch.from_numpy(arrays['model_input'][None]))[0]
        if hashes!=(digest(raw),digest(meta)):raise SampleUnavailable('SAMPLE_CHANGED')
        if any(not torch.isfinite(values[m]).all() for m in self.gallery_models):raise SampleUnavailable('INVALID_VECTOR')
        result=(values,infos,hashes)
        self.gallery_cache[key]=result
        if len(self.gallery_cache)>256:self.gallery_cache.popitem(last=False)
        return result

    def execute(self,task,sample,target=None,references=()):
        if task=='COFFEE':return super().execute(task,sample,target,references)
        if task=='VERIFICATION':return {'status':'UNAVAILABLE','reason':'FUNCTION_REMOVED'}
        if self.statuses[task]['status']!='READY':return self.statuses[task]
        try:
            for filename,expected in self.gallery_manifest['files'].items():
                if digest(ROOT/filename)!=expected:raise SampleUnavailable('PIPELINE_CHANGED_RESTART_REQUIRED')
            import torch
            from robonose_s3.handoff_bme import combine, PROVENANCE
            from robonose_s3.ensemble import groups, ranks
            query,info,hashes=self._represent(sample)
            if task=='REFERENCE':
                return {'status':'SUCCEEDED','artifact':{'schema':'robonose.product.gallery_z_bme.reference.v1',
                    'sample_id':sample['id'],'person_id':target,'raw_sha256':hashes[0],'metadata_sha256':hashes[1],
                    'pipeline_fingerprint':self.pipeline_fingerprint,'vectors':{m:query[m].tolist() for m in self.gallery_models},
                    'near_valid':query['near_valid'],'near_cnn':query['near_cnn'].tolist() if query['near_valid'] else None},
                    'preprocessing':info,'runtime_provenance':PROVENANCE,'original_runtime_parity':False}
            columns={m:{} for m in self.gallery_models};channel_distances={};near_scores={};skipped=[];valid={};seen={hashes[0]}
            for ref in sorted(references,key=lambda r:r['id']):
                if ref['id']==sample['id'] or ref['raw_sha256']==sample['raw_sha256']:continue
                if ref['raw_sha256'] in seen:
                    skipped.append({'sample_id':ref['id'],'reason':'DUPLICATE_RAW'});continue
                seen.add(ref['raw_sha256'])
                try:other,other_info,other_hashes=self._represent(ref)
                except (ValueError,OSError,KeyError) as exc:
                    skipped.append({'sample_id':ref['id'],'reason':type(exc).__name__});continue
                valid[ref['id']]=(ref,other_hashes,other_info)
                for m,model in self.gallery_models.items():columns[m][ref['id']]=model.score(query[m],other[m])
                if query['near_valid'] and other['near_valid']:
                    channel_distances[ref['id']]=(query['features36']-other['features36']).square().reshape(6,6).sum(-1).tolist()
                    near_scores[ref['id']]=float(torch.dot(query['near_cnn'],other['near_cnn']).clamp(-1,1))
            if not valid:return {'status':'NO_REFERENCE','reason':'NO_COMPATIBLE_REFERENCE','skipped_references':skipped}
            fused=combine(columns,[.15,.57,.28],features=channel_distances if query['near_valid'] else None,
                          cnn_scores=near_scores if query['near_valid'] else None)
            candidates={}
            for row in fused['ranking']:
                ref=valid[row['candidate_id']][0];person=ref['person_id']
                candidates.setdefault(person,{'person_id':person,'sample_id':ref['id'],'score':row['final_score'],
                    'base_score':row['base_score'],'component_scores':row['component_scores']})
            scores={p:c['score'] for p,c in candidates.items()};rank=ranks(scores);top=groups(scores)[0]
            for person,candidate in candidates.items():candidate['rank']=rank[person]
            for ref,original,_ in valid.values():
                raw=Path(ref['raw_path']).resolve()
                if original!=(digest(raw),digest(raw.with_name('metadata.json'))):raise SampleUnavailable('REFERENCE_CHANGED')
            if hashes!=(digest(sample['raw_path']),digest(Path(sample['raw_path']).with_name('metadata.json'))):raise SampleUnavailable('QUERY_CHANGED')
            return {'decision':'RANKED_ONLY' if len(top)==1 else 'UNCERTAIN','winner_person_id':top[0] if len(top)==1 else None,
                'candidates':sorted(candidates.values(),key=lambda c:(-c['score'],c['person_id'])),
                'score_type':'gallery_z_bme_fusion','higher_is_better':True,'calibrated':False,
                'pipeline_fingerprint':self.pipeline_fingerprint,'weights':{'v3':.15,'v4':.57,'features36':.28},
                'runtime_provenance':PROVENANCE,'original_runtime_parity':False,'experimental':True,
                'normalization_parameters':fused['normalization_parameters'],'bme_diagnostics':fused['bme_diagnostics'],
                'skipped_references':skipped,'used_reference_ids':list(valid),'preprocessing':info,
                'warnings':['INSUFFICIENT_COMPETITION'] if len(valid)==1 else []}
        except (ValueError,OSError,KeyError) as exc:
            return {'status':'UNAVAILABLE','reason':str(exc) if isinstance(exc,SampleUnavailable) else 'INVALID_GALLERY_INPUT'}


def worker(connection,model_dir,data_root,threads):
    try:
        runtime=GalleryRuntime(model_dir,data_root,threads)
        connection.send_bytes(json.dumps(runtime.statuses,allow_nan=False).encode())
        while True:
            request=json.loads(connection.recv_bytes(8*1024*1024))
            result=runtime.execute(**request['payload'])
            connection.send_bytes(json.dumps({'id':request['id'],'result':result},allow_nan=False).encode())
    except (EOFError,BrokenPipeError):pass
    finally:connection.close()
