"""Consistent local backups; restore only into a new destination, never over live DB."""
from datetime import datetime, timezone
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import uuid
import zipfile


def create_backup(settings):
    settings.backup_root.mkdir(parents=True,exist_ok=True)
    identifier=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'_'+uuid.uuid4().hex[:8]
    target=settings.backup_root/(identifier+'.zip')
    with tempfile.TemporaryDirectory(dir=settings.backup_root) as tmp:
        dbfile=Path(tmp)/'product.sqlite3'
        with closing(sqlite3.connect(settings.database_path)) as src,closing(sqlite3.connect(dbfile)) as dst:src.backup(dst)
        files={'database/product.sqlite3':dbfile}
        for p in settings.data_root.rglob('*'):
            if p.is_file() and p.name!='.writer.lock':files['datasets/'+p.relative_to(settings.data_root).as_posix()]=p
        manifest={name:hashlib.sha256(p.read_bytes()).hexdigest() for name,p in files.items()}
        with zipfile.ZipFile(target.with_suffix('.tmp'),'x',zipfile.ZIP_DEFLATED) as z:
            for name,p in files.items():z.write(p,name)
            z.writestr('manifest.json',json.dumps({'schema':'robonose.product.backup.v1','files':manifest}))
        target.with_suffix('.tmp').replace(target)
    return target


def restore_backup(archive,destination):
    destination=Path(destination).resolve()
    if destination.exists() and any(destination.iterdir()):raise ValueError('Restore destination must be new or empty')
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read('manifest.json'))
        if manifest.get('schema')!='robonose.product.backup.v1':raise ValueError('Unknown backup format')
        if len(z.namelist())!=len(set(z.namelist())):raise ValueError('Duplicate archive entries')
        if set(z.namelist())!=set(manifest['files'])|{'manifest.json'}:raise ValueError('Unexpected backup entries')
        if sum(i.file_size for i in z.infolist())>5_000_000_000:raise ValueError('Backup too large')
        for name,digest in manifest['files'].items():
            candidate=(destination/name).resolve()
            if not candidate.is_relative_to(destination) or name.startswith('/') or '\\' in name:raise ValueError('Unsafe archive path')
            if hashlib.sha256(z.read(name)).hexdigest()!=digest:raise ValueError('Backup hash mismatch')
        destination.mkdir(parents=True,exist_ok=True)
        for name in manifest['files']:
            p=destination/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(name))
    dbpath=destination/'database/product.sqlite3'
    with closing(sqlite3.connect(dbpath)) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Restored DB integrity failed')
        # Backups must not resurrect authenticated sessions after restore.
        db.execute('DELETE FROM auth_sessions');db.commit()
    config={'database_path':str(dbpath),'data_root':str(destination/'datasets'),'mode':'simulation',
            'log_path':str(destination/'logs/api.log'),'backup_root':str(destination/'backups')}
    (destination/'product.local.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    return destination/'product.local.json'
