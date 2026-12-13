"""Deterministic sample-level late fusion. No model, device or UI imports."""
import math

MEMBERS = ('v3', 'v4', 'features36')
ENSEMBLES = ('ensemble_vote', 'ensemble_rank', 'ensemble_score')
POLICY = 'anchored_midrank_atol1e-7_rtol1e-6.v1'


def close(a, b):
    return abs(a-b) <= 1e-7 + 1e-6 * max(abs(a), abs(b))


def groups(scores):
    ordered = sorted(scores, key=lambda key: (-scores[key], key))
    result = []
    for key in ordered:
        if not result or not close(scores[result[-1][0]], scores[key]):
            result.append([])
        result[-1].append(key)
    return result


def ranks(scores):
    result = {}
    position = 1
    for group in groups(scores):
        rank = (position + position + len(group)-1)/2
        result.update({key: rank for key in group})
        position += len(group)
    return result


def validate_profile(profile):
    method = profile.get('method')
    if method not in ('vote', 'rrf', 'borda', 'gallery_minmax', 'fixed_zscore'):
        raise ValueError('Unsupported fusion method')
    weights = profile.get('weights', {})
    if set(weights) != set(MEMBERS) or any(
        not isinstance(w, (int, float)) or isinstance(w, bool) or not math.isfinite(w)
        or not math.isclose(w, 1/3, abs_tol=1e-12, rel_tol=0) for w in weights.values()
    ):
        raise ValueError('Approved ensemble weights must each equal 1/3')
    if profile.get('tie_policy') != POLICY or not profile.get('version'):
        raise ValueError('Unsupported or unversioned tie policy')
    if method == 'rrf' and (not isinstance(profile.get('k'), (int, float))
                            or not math.isfinite(profile['k']) or profile['k'] <= 0):
        raise ValueError('RRF k must be finite and positive')
    if method == 'fixed_zscore':
        for member in MEMBERS:
            values = profile.get('calibration', {}).get(member, {})
            if not math.isfinite(values.get('mean', math.nan)) or not math.isfinite(values.get('std', math.nan)) or values['std'] <= 1e-7:
                raise ValueError('Missing or degenerate fixed calibration')


def fuse(columns, profile):
    """columns[member][candidate UUID] are unrounded, higher-is-better scores."""
    validate_profile(profile)
    if set(columns) != set(MEMBERS):
        raise ValueError('All three members are required')
    ids = set(columns['v3'])
    if any(set(columns[m]) != ids for m in MEMBERS):
        raise ValueError('All members must use the same effective gallery')
    if any(not math.isfinite(v) for m in MEMBERS for v in columns[m].values()):
        raise ValueError('Nonfinite component score')
    if not ids:
        return {'status': 'UNAVAILABLE', 'winner_id': None, 'top_tied_ids': [],
                'ranking': [], 'warnings': [], 'abstentions': [], 'member_top1': {}}
    method = profile['method']
    member_ranks = {m: ranks(columns[m]) for m in MEMBERS}
    member_top = {m: groups(columns[m])[0] for m in MEMBERS}
    abstentions = [m for m in MEMBERS if len(member_top[m]) != 1]
    values = {}; normalization = {}; warnings = []
    for m in MEMBERS:
        scores = columns[m]
        if method == 'vote':
            values[m] = {i: int(member_top[m] == [i]) for i in ids}
        elif method == 'rrf':
            values[m] = {i: 1/(profile['k']+member_ranks[m][i]) for i in ids}
        elif method == 'borda':
            values[m] = {i: (len(ids)-member_ranks[m][i])/(len(ids)-1) if len(ids)>1 else 0 for i in ids}
        elif method == 'gallery_minmax':
            lo, hi = min(scores.values()), max(scores.values())
            normalization[m] = {'min': lo, 'max': hi}
            if close(lo, hi):
                values[m] = {i: 0.0 for i in ids}
                warnings.append(m+': UNINFORMATIVE_RANGE')
            else:
                values[m] = {i: (scores[i]-lo)/(hi-lo) for i in ids}
        else:
            c = profile['calibration'][m]
            normalization[m] = c
            values[m] = {i: (scores[i]-c['mean'])/c['std'] for i in ids}
    totals = {i: sum(profile['weights'][m]*values[m][i] for m in MEMBERS) for i in ids}
    if any(not math.isfinite(v) for v in totals.values()):
        raise ValueError('Nonfinite fusion score')
    top = groups(totals)[0]
    winner = top[0] if len(top)==1 else None
    status = 'RANKED' if winner else 'TIED'
    if method == 'vote':
        winner = next((i for i in sorted(ids) if sum(values[m][i] for m in MEMBERS)>=2), None)
        status = 'CONSENSUS' if winner else 'NO_CONSENSUS'
    if len(ids) == 1:
        warnings.append('INSUFFICIENT_COMPETITION')
    final_ranks = ranks(totals)
    rows = []
    for position, i in enumerate(sorted(ids, key=lambda i: (-totals[i], i)), 1):
        row = {'candidate_id': i, 'rank': final_ranks[i], 'display_position': position,
               'score': totals[i], 'fusion_score': totals[i],
               'component_scores': {m: columns[m][i] for m in MEMBERS},
               'component_ranks': {m: member_ranks[m][i] for m in MEMBERS},
               'normalized_scores': {m: values[m][i] for m in MEMBERS},
               'contributions': {m: profile['weights'][m]*values[m][i] for m in MEMBERS},
               'distance': -columns['features36'][i]}
        if method == 'vote':
            row['votes'] = sum(values[m][i] for m in MEMBERS)
        rows.append(row)
    return {'status': status, 'winner_id': winner, 'top_tied_ids': top if len(top)>1 else [],
            'ranking': rows, 'warnings': warnings, 'abstentions': abstentions,
            'member_top1': member_top, 'normalization_parameters': normalization}
