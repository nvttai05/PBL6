"""Prepare a fresh managed release tree without touching the running service."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3

from product_updater.bundle import TARGET, SCHEMA, fingerprint
from product_updater.manager import atomic, validate_host


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--frontend',type=Path,required=True)
    parser.add_argument('--venv',type=Path,required=True)
    parser.add_argument('--config',type=Path,required=True,help='Reviewed config with absolute persistent paths')
    parser.add_argument('--wheelhouse',type=Path,action='append',required=True)
    parser.add_argument('--product-port',type=int,default=8001)
    parser.add_argument('--updater-port',type=int,default=8011)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--baseline-version',default='0.7.0')
    parser.add_argument('--test',action='store_true')
    args=parser.parse_args()
    validate_host()
    os.umask(0o077)
    config=json.loads(args.config.read_bytes())
    if args.test and (config.get('mode')!='simulation' or config.get('hardware_enabled') or config.get('serial_port')):
        parser.error('Staging requires simulation and no Serial')
    for field in ('database_path','data_root','backup_root','log_path'):
        if not Path(config.get(field,'')).is_absolute():
            parser.error('Absolute persistent path required: '+field)
    extensions = Path(config.get('model_extension_root', ''))
    database = Path(config['database_path'])
    if not extensions.is_absolute() or not extensions.is_dir():
        parser.error('Absolute local model_extension_root required')
    with sqlite3.connect(database.as_uri()+'?mode=ro',uri=True) as db:
        revision=db.execute('SELECT version_num FROM alembic_version').fetchone()[0]
    if revision != SCHEMA:
        parser.error('The persistent database must already use '+SCHEMA)
    if not config['allowed_origins'] or args.origin not in config['allowed_origins']:
        parser.error('Origin must be in the reviewed config')
    if not args.origin.startswith('https://') or not config.get('cookie_secure'):
        parser.error('Use the existing HTTPS origin and Secure cookie')
    root=args.root.absolute()
    source=args.source.resolve()
    venv=args.venv.resolve()
    if not (venv/'bin/python').is_file():
        parser.error('Missing baseline venv')
    root.mkdir(mode=0o700)
    seed=root/'releases/baseline'
    seed.mkdir(parents=True)
    for name in ('product','robonose_s3','models','BAN_GIAO_ROBONOSE_3_MODELS'):
        shutil.copytree(source/name,seed/name,ignore=shutil.ignore_patterns('__pycache__','frontend','node_modules'))
    shutil.copytree(args.frontend,seed/'frontend')
    (seed/'.venv').symlink_to(venv)
    shared=root/'shared'
    keys=shared/'trusted-release-keys'
    keys.mkdir(parents=True)
    config.update(host='127.0.0.1',port=args.product_port,update_root=str(root),frontend_path=str(seed/'frontend'),
                  ai_model_dir='models/rescnn64/20261119_053351_6b8717')
    atomic(shared/'product.local.json',config)
    atomic(shared/'updater.local.json', {
        'root':str(root),'seed':str(seed),'keys':str(keys),
        'database':config['database_path'],'product_config':str(shared/'product.local.json'),
        'wheelhouses':[str(path.resolve(strict=True)) for path in args.wheelhouse],
        'unit':'robonose-product-update-test.service' if args.test else 'robonose-product-managed.service',
        'product_port':args.product_port,'updater_port':args.updater_port,'origin':args.origin,
    })
    atomic(seed/'release.json',{'release_id':'baseline','version':args.baseline_version,
           'built_at':'2026-12-18T00:00:00+00:00','changelog':'Bản mốc trước chuyển sang updater',
           'target':TARGET,'compatibility':{'updater':1,'backend':1,'database':SCHEMA,'models':fingerprint(seed)},
           'key_id':'local-baseline'})
    (root/'current').symlink_to('releases/baseline')
    print(root)


if __name__=='__main__':
    main()
