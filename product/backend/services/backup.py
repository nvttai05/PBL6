"""Local backups and atomic restore into an empty destination."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import uuid
import zipfile

SCHEMA = 'robonose.product.backup.v1'
DATABASE = 'database/product.sqlite3'
MAX_BACKUP_BYTES = 5_000_000_000
MAX_MANIFEST_BYTES = 8 * 1024 * 1024


def create_backup(settings):
    settings.backup_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    identifier = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '_' + uuid.uuid4().hex[:8]
    target = settings.backup_root / (identifier + '.zip')
    with tempfile.TemporaryDirectory(dir=settings.backup_root) as tmp:
        scratch = Path(tmp)
        dbfile = scratch / 'product.sqlite3'
        with closing(sqlite3.connect(settings.database_path)) as src, closing(sqlite3.connect(dbfile)) as dst:
            src.backup(dst)
        files = {DATABASE: dbfile}
        for path in settings.data_root.rglob('*'):
            if path.is_symlink():
                raise ValueError('Backup data contains a symbolic link')
            if path.is_file() and path.name != '.writer.lock':
                files['datasets/' + path.relative_to(settings.data_root).as_posix()] = path
        manifest = {}
        with tempfile.NamedTemporaryFile(dir=scratch) as archive:
            with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
                for name, path in files.items():
                    with path.open('rb') as source:
                        digest = hashlib.sha256()
                        with z.open(name, 'w', force_zip64=True) as entry:
                            for block in iter(lambda: source.read(1024 * 1024), b''):
                                digest.update(block)
                                entry.write(block)
                    manifest[name] = digest.hexdigest()
                z.writestr('manifest.json', json.dumps({'schema': SCHEMA, 'files': manifest}))
            # The private temporary directory cleans up failed writes.
            os.link(archive.name, target)
    return target


def restore_backup(archive, destination):
    destination = Path(destination).absolute()
    if destination.is_symlink() or (destination.exists() and any(destination.iterdir())):
        raise ValueError('Restore destination must be new or empty')
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp) / 'restore'
        infos = z.infolist()
        names = {item.filename for item in infos}
        if len(names) != len(infos):
            raise ValueError('Duplicate archive entries')
        if sum(item.file_size for item in infos) > MAX_BACKUP_BYTES:
            raise ValueError('Backup too large')
        if z.getinfo('manifest.json').file_size > MAX_MANIFEST_BYTES:
            raise ValueError('Backup manifest too large')
        manifest = json.loads(z.read('manifest.json'))
        if not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA:
            raise ValueError('Unknown backup format')
        files = manifest.get('files')
        if not isinstance(files, dict) or DATABASE not in files or names != set(files) | {'manifest.json'}:
            raise ValueError('Unexpected backup entries')
        root.mkdir(mode=0o700)
        for name, digest in files.items():
            member = PurePosixPath(name)
            if (member.is_absolute() or '..' in member.parts or '\\' in name or
                    name != member.as_posix() or
                    (name != DATABASE and (len(member.parts) < 2 or member.parts[0] != 'datasets'))):
                raise ValueError('Unsafe archive path')
            target = root / member
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with z.open(name) as source, target.open('xb+') as output:
                target.chmod(0o600)
                shutil.copyfileobj(source, output, length=1024 * 1024)
                output.seek(0)
                if hashlib.file_digest(output, 'sha256').hexdigest() != digest:
                    raise ValueError('Backup hash mismatch')

        with closing(sqlite3.connect(root / DATABASE)) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Restored DB integrity failed')
            db.execute('DELETE FROM auth_sessions')
            db.commit()
        config = {'database_path': str(destination / DATABASE), 'data_root': str(destination / 'datasets'),
                  'mode': 'simulation', 'log_path': str(destination / 'logs/api.log'),
                  'backup_root': str(destination / 'backups')}
        config_file = root / 'product.local.json'
        config_file.write_text(json.dumps(config, indent=2), encoding='utf-8')
        config_file.chmod(0o600)
        root.rename(destination)
    return destination / 'product.local.json'
