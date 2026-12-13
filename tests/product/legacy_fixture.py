"""Synthetic signals for real-weight integration, never hardware accuracy evidence."""
import csv
import hashlib
import json
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT/'models/rescnn64/20261119_053351_6b8717'


def make_sample(folder, variation=1, person_id=None):
    from robonose_s3.rescnn64 import MODEL_CHANNELS
    folder = Path(folder)
    folder.mkdir(parents=True)
    trial = str(uuid.uuid4())
    compatibility = json.loads((MODEL/'artifact.json').read_text())['compatibility']
    config = dict(compatibility)
    config['device_configuration'] = dict(compatibility)
    metadata = {'schema': 'robonose.dataset.v1', 'status': 'COMPLETE',
        'trial_id': trial, 'session_id': str(uuid.uuid4()), 'started_at': '2026-12-04T08:00:00+07:00',
        'export_finalized': True, 'config': config, 'intervals': []}
    sensors = ('tgs2602', 'mq3_1', 'mq135_2', 'mq3_2', 'bme688')
    fields = ['schema', 'trial_id', 'mono_s', 'phase', 'phase_elapsed_s', 'context_straddled',
              *(key for key, _ in MODEL_CHANNELS),
              *(f'{s}_{flag}' for s in sensors for flag in ('status', 'fresh', 'valid')),
              'gas_valid', 'heater_stable', 'new_data']
    with (folder/'raw.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        mono = 0
        for phase, count in (('BASELINE', 60), ('WAIT_EXPOSURE', 90), ('EXPOSURE', 120), ('RECOVERY', 60)):
            metadata['intervals'].append({'phase': phase, 'start_mono_s': mono, 'end_mono_s': mono+count})
            for elapsed in range(count):
                bases = (1., 2., 3., 4., 10000., 55.)
                values = [b*(1+variation*(.005+i*.0005)*(1+elapsed/120)) if phase=='EXPOSURE' else b
                          for i,b in enumerate(bases)]
                row = dict(zip((key for key,_ in MODEL_CHANNELS), values))
                row.update(schema=metadata['schema'], trial_id=trial, mono_s=mono, phase=phase,
                           phase_elapsed_s=elapsed, context_straddled=False,
                           gas_valid=True, heater_stable=True, new_data=True)
                for sensor in sensors:
                    row.update({sensor+'_status':'OK',sensor+'_fresh':True,sensor+'_valid':True})
                writer.writerow(row)
                mono += 1
    (folder/'metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
    return {'id': str(uuid.uuid4()), 'person_id': person_id, 'raw_path': str(folder/'raw.csv'),
        'raw_sha256': hashlib.sha256((folder/'raw.csv').read_bytes()).hexdigest(), 'metadata': metadata,
        'phase_intervals': metadata['intervals'], 'mode': 'SIMULATED', 'qc': {},
        'collection_protocol_version': 'product_auto_60_90_120_60.v1',
        'config': {'baseline_s':60,'wait_prepare_s':30,'wait_stabilize_s':60,'exposure_s':120,
                   'recovery_s':60,'simulation_speed':1,'collection_protocol_version':'product_auto_60_90_120_60.v1'}}


def seed_sample(db, settings, owner, sample, reference=False):
    from product.backend.models import Measurement, OdorSample
    m = Measurement(owner_id=owner, person_id=sample['person_id'], trial_uuid=sample['metadata']['trial_id'],
        purpose='ENROLLMENT' if reference else 'IDENTIFICATION', status='COMPLETED',
        config=sample['config'], idempotency_key=str(uuid.uuid4()))
    db.add(m); db.flush()
    s = OdorSample(id=sample['id'], measurement_id=m.id, owner_id=owner,
        reference_person_id=sample['person_id'], reference_status='REGISTERED' if reference else 'QUERY',
        display_name='Mẫu kiểm thử tổng hợp', mode=sample['mode'],
        folder=str(Path(sample['raw_path']).parent.relative_to(settings.data_root)),
        raw_sha256=sample['raw_sha256'], process_status='COMPLETE', finalized=True, qc={})
    db.add(s); db.commit()
    return s.id
