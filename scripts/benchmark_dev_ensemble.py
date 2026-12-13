"""Read-only, labelled sample retrieval evaluation. Never starts acquisition."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from robonose_s3.comparison_models import ComparisonModels
from robonose_s3.ensemble import MEMBERS, ENSEMBLES, fuse, groups


def evaluate(manifest, registry, output):
    if manifest.get('schema') != 'robonose.ensemble.benchmark.v1':
        raise ValueError('Invalid benchmark manifest schema')
    if not manifest.get('split_description'):
        raise ValueError('An explicit split_description is required')
    labels = manifest['labels']  # Explicit operator-verified UUID -> person label; never inferred from names.
    if not manifest.get('queries') or not all(isinstance(v,str) and v.strip() for v in labels.values()):
        raise ValueError('Queries and nonempty explicit labels are required')
    records = []; methods = (*MEMBERS, *ENSEMBLES)
    for item in manifest['queries']:
        q = item['reference_id']; candidates = item['candidate_ids']
        if q not in labels or any(i not in labels for i in candidates):
            raise ValueError('Every query and candidate requires a ground-truth label')
        record = {'reference_id': q, 'person_id': labels[q], 'requested_gallery': candidates,
                  'correct': {m: False for m in methods}, 'mrr': {m: 0. for m in methods},
                  'coverage': {m: False for m in methods}}
        start = time.monotonic()
        try:
            result = registry.compare(q, candidates, registry.selection('ensemble_rank'))
            columns = {m: {r['candidate_id']: r['component_scores'][m] for r in result['ranking']} for m in MEMBERS}
            rankings = {}
            for m in MEMBERS:
                tied = groups(columns[m]) if columns[m] else []
                winner = tied[0][0] if tied and len(tied[0])==1 else None
                from robonose_s3.ensemble import ranks
                rankings[m] = (winner, ranks(columns[m]), 'RANKED' if winner else 'TIED')
            for m in ENSEMBLES:
                fused = fuse(columns, registry.selection(m)['profile'])
                rankings[m] = (fused['winner_id'], {r['candidate_id']:r['rank'] for r in fused['ranking']}, fused['status'])
            record.update(effective_gallery=result['effective_gallery'], score_columns=columns,
                          pipeline_fingerprint=result['pipeline_fingerprint'],
                          trace_path=result.get('trace_path'), outcomes={})
            for m, (winner, ranking, status) in rankings.items():
                record['outcomes'][m] = {'winner_id': winner, 'status': status, 'ranks': ranking}
                record['coverage'][m] = winner is not None
                record['correct'][m] = winner is not None and labels[winner]==labels[q]
                same = [r for i,r in ranking.items() if labels[i]==labels[q]]
                record['mrr'][m] = 1/min(same) if same else 0.
                # E1 abstention is not a successful retrieval for aggregate MRR.
                if m=='ensemble_vote' and winner is None: record['mrr'][m]=0.
        except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
            record['error'] = type(exc).__name__+': '+str(exc)
        record['latency_s'] = time.monotonic()-start
        records.append(record)
    summary = {}
    for m in methods:
        by_person = defaultdict(list)
        for r in records: by_person[r['person_id']].append(int(r['correct'][m]))
        covered = [r for r in records if r['coverage'][m]]
        summary[m] = {'top1_micro': statistics.mean(int(r['correct'][m]) for r in records),
                      'top1_macro_person': statistics.mean(statistics.mean(v) for v in by_person.values()),
                      'coverage': len(covered)/len(records),
                      'top1_on_covered': statistics.mean(int(r['correct'][m]) for r in covered) if covered else None,
                      'mrr_midrank': statistics.mean(r['mrr'][m] for r in records)}
    double_fault = {a+'+'+b: statistics.mean(int(not r['correct'][a] and not r['correct'][b]) for r in records)
                    for a,b in (('v3','v4'),('v3','features36'),('v4','features36'))}
    report = {'schema':'robonose.ensemble.benchmark.result.v1', 'created_at':datetime.now(timezone.utc).isoformat(),
              'evaluation_kind':'EXPLORATORY_NOT_INDEPENDENT_ACCURACY_CERTIFICATION',
              'manifest':manifest, 'profiles':registry.profiles, 'query_count':len(records),
              'summary':summary, 'records':records, 'double_fault':double_fault,
              'oracle_top1':statistics.mean(int(any(r['correct'][m] for m in MEMBERS)) for r in records),
              'unique_correct':{m:sum(r['correct'][m] and sum(r['correct'][k] for k in MEMBERS)==1 for r in records) for m in MEMBERS},
              'failures':sum('error' in r for r in records),
              'notes':['Sample-level retrieval; labels supplied explicitly by operator.',
                       'All queries, including failures/abstentions, remain in metric denominators.',
                       'MRR uses the best same-person sample midrank; E1 abstention is zero.',
                       'No normalization fitting, weight selection, training, or hardware access.']}
    (output/'benchmark.json').write_text(json.dumps(report,ensure_ascii=True,allow_nan=False,indent=2),encoding='utf-8')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--config',type=Path,default=ROOT/'configs/dev_comparison_models.json')
    parser.add_argument('--output',type=Path,default=ROOT/'runtime/ensemble_benchmark'/uuid.uuid4().hex)
    args=parser.parse_args()
    output=args.output.resolve()
    if not output.is_relative_to((ROOT/'runtime').resolve()):
        parser.error('Output must be inside workspace runtime, never data/model folders')
    output.mkdir(parents=True,exist_ok=False)
    raw=args.manifest.read_bytes();manifest=json.loads(raw)
    roots=[(args.manifest.resolve().parent/Path(p)).resolve() for p in manifest['roots']]
    registry=ComparisonModels(args.config,roots)
    registry.config['ensemble_trace_root']=str((output/'traces').relative_to(ROOT))
    try:
        report=evaluate(manifest,registry,output)
        (output/'manifest.sha256').write_text(hashlib.sha256(raw).hexdigest(),encoding='ascii')
        print(json.dumps({'output':str(output),'query_count':report['query_count'],'failures':report['failures']}))
    finally:registry.close()


if __name__=='__main__':main()
