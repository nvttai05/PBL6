"""Recorded Product timing and the acquisition phases used by the scoring models."""

SCORE_PHASE_DURATIONS = {
    'baseline_s': 60,
    'wait_prepare_s': 30,
    'wait_stabilize_s': 60,
    'exposure_s': 120,
}
DEFAULT_RECOVERY_S = 30
LEGACY_PROTOCOL = 'product_auto_60_90_120_60.v1'


def collection_protocol(config):
    wait = config['wait_prepare_s'] + config['wait_stabilize_s']
    return f"product_auto_{config['baseline_s']}_{wait}_{config['exposure_s']}_{config['recovery_s']}.v1"


def uses_score_phases(config):
    return all(config.get(name) == duration for name, duration in SCORE_PHASE_DURATIONS.items())
