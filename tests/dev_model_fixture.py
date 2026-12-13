"""Generated input contracts for real-weight dev web tests, never hardware evidence."""
import csv
import json
from pathlib import Path
import uuid

ROOT=Path(__file__).resolve().parents[1]


def trial(folder,variation=1,wait=90,route='SAMPLE'):
    from robonose_s3.rescnn64 import MODEL_CHANNELS
    folder=Path(folder);folder.mkdir(parents=True)
    identifier=str(uuid.uuid4())
    compat=json.loads((ROOT/'BAN_GIAO_ROBONOSE_3_MODELS/shared_rescnn64/bundle_artifact.json').read_text())['compatibility']
    config={**compat,'device_configuration':dict(compat)}
    metadata={'schema':'robonose.dataset.v1','status':'COMPLETE','export_finalized':True,
        'trial_id':identifier,'session_id':str(uuid.uuid4()),'started_at':'2026-12-08T08:00:00+07:00',
        'mode':'SIMULATED','name':folder.name,'config':config}
    sensors=('tgs2602','mq3_1','mq135_2','mq3_2','bme688')
    fields=['schema','trial_id','mono_s','phase','phase_elapsed_s','air_path_commanded','context_straddled',
        *(k for k,_ in MODEL_CHANNELS),*(f'{s}_{flag}' for s in sensors for flag in ('status','fresh','valid')),
        'gas_valid','heater_stable','new_data']
    mono=0
    with (folder/'raw.csv').open('w',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fields);writer.writeheader()
        for phase,count in (('BASELINE',60),('WAIT_EXPOSURE',wait),('EXPOSURE',120),('RECOVERY',60)):
            for elapsed in range(count):
                values=[]
                for i,base in enumerate((1.,2.,3.,4.,10000.,55.)):
                    factor=variation*(.004+i*.0002)*(1+elapsed/120) if phase=='EXPOSURE' else variation*.001 if phase=='WAIT_EXPOSURE' else 0
                    values.append(base*(1+factor))
                row=dict(zip((k for k,_ in MODEL_CHANNELS),values))
                row.update(schema=metadata['schema'],trial_id=identifier,mono_s=mono,phase=phase,
                    phase_elapsed_s=elapsed,air_path_commanded=route if phase=='WAIT_EXPOSURE' else 'SAMPLE',
                    context_straddled=False,gas_valid=True,heater_stable=True,new_data=True)
                for sensor in sensors:row.update({sensor+'_status':'OK',sensor+'_fresh':True,sensor+'_valid':True})
                writer.writerow(row);mono+=1
    (folder/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False),encoding='utf-8')
    return identifier
