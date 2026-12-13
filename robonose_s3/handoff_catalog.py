"""Staged handoff entries. Never guess feature extraction from checkpoint shapes."""
from pathlib import Path
import hashlib
import json

SPECS = {
    'handoff_gallery_z_bme': ('Gallery Z + BME · 15/57/28', 'gallery_fixed_bme/gallery_z_bme.pt'),
    'handoff_fixed_z_bme': ('Fixed Z + BME · 8/66/26', 'gallery_fixed_bme/fixed_z_bme.pt'),
    'handoff_dms': ('DMS · chọn expert', 'learned_fusion/01_dynamic_model_selection.pt'),
    'handoff_moe': ('MoE · gate đã học', 'learned_fusion/02_mixture_of_experts.pt'),
    'handoff_rerank': ('Candidate Reranking · Linear6', 'learned_fusion/03_candidate_reranking.pt'),
    'handoff_multi_rerank': ('Multi-Preprocessing · Linear17', 'learned_fusion/04_multi_preprocessing_reranking.pt'),
}
HANDOFF_KEYS = tuple(SPECS)
RECONSTRUCTED_KEYS = ('handoff_gallery_z_bme', 'handoff_fixed_z_bme')


def staged_entries(root, config):
    """Advertise honest blocked states, independently of the working seven models."""
    path = root / config.get('handoff_manifest', 'configs/dev_handoff_manifest.json')
    error = None; manifest = {}
    try:
        manifest = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(manifest,dict) or manifest.get('schema')!='robonose.handoff.staged.v1' or not isinstance(manifest.get('files'),dict):
            raise ValueError('Invalid handoff manifest schema/files')
        bundle = (root / manifest['root']).resolve()
        for name, expected in manifest['files'].items():
            target = (bundle/name).resolve()
            if not target.is_relative_to(bundle) or hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
                raise ValueError('Handoff artifact changed: '+name)
    except (OSError, ValueError, KeyError) as exc:
        error = str(exc)
        manifest = {}
    result = {}
    for key, (name, artifact) in SPECS.items():
        result[key] = {'model_key': key, 'display_name': name, 'type': 'handoff',
            'artifact_verified': error is None,
            'status': 'UNAVAILABLE', 'blocker': 'MISSING_REVIEWED_RUNTIME_AND_GOLDEN_PARITY',
            'reason': error or 'Thiếu runtime gốc scripts.compare_ensemble_trials và feature builder; chưa nghiệm thu parity. Không chạy công thức phỏng đoán.',
            'configuration': 'handoff_20261210/'+key, 'metric': 'handoff_ranking',
            'vector_dims': None, 'calibrated': False, 'checkpoint': artifact,
            'checkpoint_sha256': manifest.get('files', {}).get(artifact),
            'runtime_smoothing': 'v4_unfiltered_required',
            'required_sources': ['scripts/compare_ensemble_trials.py',
                                 'scripts/benchmark_learned_ensemble.py',
                                 'scripts/benchmark_robust_ensemble.py']}
    return result
