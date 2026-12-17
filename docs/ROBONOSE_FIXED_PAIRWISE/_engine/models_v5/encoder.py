"""Offline ResCNN64 adaptation for V5. December recordings never enter fitting."""

from copy import deepcopy

import torch
from torch.nn import functional as F

from models_v2.improve import stacked

from .preprocessing import DEFAULT_CHECKPOINT, StableCorrector, load_corrector, transform


TUNE_EPOCHS = 8
TUNE_LR = 1e-4
TUNABLE_PREFIXES = ("features.5.", "embedding.")
VARIANTS = {"frozen": (False, False), "frozen_guard": (False, True),
            "tuned": (True, False), "tuned_guard": (True, True)}


def guarded(corrector):
    model = StableCorrector(gain=corrector.gain, relative_context=corrector.relative_context)
    model.load_state_dict(corrector.state_dict(), strict=True)
    return model.eval()


def tune(encoder, trials, corrector, *, prefixes=TUNABLE_PREFIXES, coverage=None):
    cnn = deepcopy(encoder.model).requires_grad_(False).eval()
    for name, parameter in cnn.named_parameters():
        if name.startswith(prefixes):
            parameter.requires_grad_(True)
    baseline, exposure = stacked(trials)
    with torch.no_grad():
        corrected = corrector(baseline, exposure)
        anchor = encoder.model.encode(exposure)
    labels = torch.tensor([encoder.labels.index(row.label) for row in trials])
    sessions = {session: i for i, session in enumerate(sorted({row.session for row in trials}))}
    session_ids = torch.tensor([sessions[row.session] for row in trials])
    weights = torch.bincount(labels, minlength=len(encoder.labels)).clamp_min(1).float().rsqrt()
    optimizer = torch.optim.AdamW((p for p in cnn.parameters() if p.requires_grad), lr=TUNE_LR)
    rng = torch.Generator().manual_seed(42)
    for _ in range(TUNE_EPOCHS):
        for ids in torch.randperm(len(trials), generator=rng).split(24):
            z = cnn.encode(corrected[ids])
            y = labels[ids]
            ce = F.cross_entropy(12 * z @ F.normalize(cnn.classifier.weight, dim=1).T, y, weight=weights)
            pair = z @ z.T
            different_session = session_ids[ids, None] != session_ids[None, ids]
            positive = (y[:, None] == y[None, :]) & different_session
            negative = (y[:, None] != y[None, :]) & different_session
            eligible = positive.any(1) & negative.any(1)
            if coverage is not None:
                for label, used in zip(y.tolist(), eligible.tolist(), strict=True):
                    counts = coverage.setdefault(encoder.labels[label], {"eligible": 0, "visits": 0})
                    counts["eligible"] += int(used)
                    counts["visits"] += 1
            rank = z.new_zeros(())
            if eligible.any():
                hard_positive = pair.masked_fill(~positive, torch.inf).amin(1)[eligible]
                hard_negative = pair.masked_fill(~negative, -torch.inf).amax(1)[eligible]
                rank = (0.15 + hard_negative - hard_positive).relu().mean()
            stability = (1 - (z * anchor[ids]).sum(1)).mean()
            loss = ce + 0.5 * rank + 0.1 * stability
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
    return cnn.requires_grad_(False).eval()


def fit_variant(encoder, trials, corrector, variant):
    tuned, guard = VARIANTS[variant]
    mlp = guarded(corrector) if guard else corrector
    return mlp, tune(encoder, trials, mlp) if tuned else encoder.model


def vectors(trials, model):
    corrector, cnn = model
    baseline, exposure = stacked(trials)
    with torch.inference_mode():
        return cnn.encode(corrector(baseline, exposure))


def adapted_weights(cnn):
    return {name: value for name, value in cnn.state_dict().items() if name.startswith(TUNABLE_PREFIXES)}


def load_model(encoder, path=DEFAULT_CHECKPOINT):
    checkpoint, corrector = load_corrector(encoder, path)
    weights = checkpoint.get("encoder_adaptation")
    if not weights:
        return checkpoint, (corrector, encoder.model)
    if set(weights) != set(adapted_weights(encoder.model)):
        raise ValueError("Checkpoint includes unsupported ResCNN64 adaptation layers.")
    cnn = deepcopy(encoder.model)
    cnn.load_state_dict({**cnn.state_dict(), **weights}, strict=True)
    return checkpoint, (corrector, cnn.eval())


def embedding(folder, encoder, model):
    corrector, cnn = model
    _, _, adjusted, info = transform(folder, encoder, corrector)
    with torch.inference_mode():
        return cnn.encode(adjusted[None])[0], info
