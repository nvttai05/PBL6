"""Portable RoboNose release format. Signing and verification use OpenSSL Ed25519."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import struct
import tempfile
import time
import zipfile

APP = 'robonose-product'
TARGET = {'os': 'debian-12', 'architecture': 'aarch64', 'python': '3.11'}
SCHEMA = '0003_model_selection'
MAX_UPLOAD = 1024**3
MAX_TOTAL = 2 * 1024**3
MAX_FILES = 2048
META_LIMIT = 512 * 1024
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}\Z')
HASH = re.compile(r'[0-9a-f]{64}\Z')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fingerprint(root):
    fields = ['product/ai_extensions/gallery_z_bme/manifest.json',
              'product/ai_extensions/legacy_models/manifest.json']
    return hashlib.sha256(''.join(digest(root / f) for f in fields).encode()).hexdigest()


def valid_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError('ID release hoặc khóa không hợp lệ')
    return value


def permitted(name):
    path = PurePosixPath(name)
    if name.startswith('wheels/'):
        if not re.fullmatch(r'wheels/[A-Za-z0-9_.+-]{1,240}\.whl', name):
            return False
        platforms = path.stem.rsplit('-', 1)[-1].split('.')
        return platforms == ['any'] or all(platform.endswith('_aarch64') for platform in platforms)
    if (name != path.as_posix() or path.is_absolute() or
            any(not ID.fullmatch(part) or part in ('.', '..') for part in path.parts)):
        return False
    if name.startswith('product/backend/'):
        return path.suffix == '.py' and 'migrations' not in path.parts
    if name.startswith('frontend/'):
        return path.suffix in ('.html', '.css', '.js', '.woff2', '.txt', '.svg', '.png', '.ico')
    return name == 'requirements.lock'


def unique_json(data):
    def object_from_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Manifest có khóa trùng')
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=object_from_pairs)


def signature(private_or_public, message, sig=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = root / 'manifest'
        data.write_bytes(message)
        file = root / 'signature'
        args = ['openssl', 'pkeyutl', '-rawin', '-inkey', str(private_or_public), '-in', str(data)]
        if sig is None:
            subprocess.run([*args, '-sign', '-out', str(file)], check=True, timeout=15)
            result = file.read_bytes()
            if len(result) != 64:
                raise ValueError('Yêu cầu khóa Ed25519')
            return result
        if len(sig) != 64:
            raise ValueError('Chữ ký Ed25519 không hợp lệ')
        file.write_bytes(sig)
        check = subprocess.run(['openssl', 'pkey', '-pubin', '-in', str(private_or_public),
                                '-text_pub', '-noout'], capture_output=True, timeout=10)
        if check.returncode or not check.stdout.startswith(b'ED25519 Public-Key:'):
            raise ValueError('Yêu cầu khóa công khai Ed25519')
        result = subprocess.run([*args, '-verify', '-pubin', '-sigfile', str(file)],
                                capture_output=True, timeout=15)
        if result.returncode:
            raise ValueError('Chữ ký không khớp khóa tin cậy')


def validate_lock(content):
    rows = content.decode('ascii').splitlines()
    pins = set()
    for row in rows:
        row = row.strip()
        if not row or row.startswith('#'):
            continue
        m = re.fullmatch(r'([A-Za-z0-9_.-]+)==([A-Za-z0-9+_.!-]+)(?: --hash=sha256:[a-f0-9]{64})+', row)
        if not m:
            raise ValueError('Lock chỉ chấp nhận package==version và SHA-256')
        name = re.sub(r'[-_.]+', '-', m[1].lower())
        if name in pins:
            raise ValueError('Lock có package trùng')
        pins.add(name)
    if not {'torch', 'fastapi', 'uvicorn', 'sqlalchemy'} <= pins:
        raise ValueError('Lock thiếu dependency Product')


def verify(archive, keys, expected, destination=None, *, rate_limit=None):
    if archive.stat().st_size > MAX_UPLOAD:
        raise ValueError('ZIP quá lớn')
    with zipfile.ZipFile(archive) as package:
        entries = package.infolist()
        names = {entry.filename.casefold() for entry in entries}
        if len(names) != len(entries) or len(entries) > MAX_FILES:
            raise ValueError('ZIP có tên trùng hoặc quá nhiều file')
        if sum(entry.file_size for entry in entries) > MAX_TOTAL:
            raise ValueError('Dữ liệu giải nén vượt giới hạn')
        for entry in entries:
            name = entry.filename
            if entry.orig_filename != name or entry.is_dir() or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError('ZIP chỉ chứa file thường')
            extra = entry.extra
            while extra:
                if len(extra) < 4:
                    raise ValueError('ZIP extra field không hợp lệ')
                kind, size = struct.unpack_from('<HH', extra)
                if kind not in (0x0001, 0x5455) or len(extra) < size + 4:
                    raise ValueError('ZIP có metadata file không hỗ trợ')
                extra = extra[size + 4:]
            if entry.flag_bits & 1 or entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
                raise ValueError('ZIP dùng định dạng file không hỗ trợ')
            if name not in ('manifest.json', 'manifest.sig') and not permitted(name):
                raise ValueError('ZIP chứa đường dẫn ngoài phạm vi cập nhật')
        if package.getinfo('manifest.json').file_size > META_LIMIT or package.getinfo('manifest.sig').file_size != 64:
            raise ValueError('Metadata vượt giới hạn')
        raw = package.read('manifest.json')
        manifest = unique_json(raw)
        key = valid_id(manifest['key_id'])
        public_key = keys / (key + '.pem')
        if not public_key.is_file() or public_key.is_symlink():
            raise ValueError('Key ID chưa được tin cậy')
        signature(public_key, raw, package.read('manifest.sig'))
        if set(manifest) != {'format', 'application_id', 'release_id', 'version', 'built_at', 'changelog', 'target',
                            'compatibility', 'key_id', 'files'}:
            raise ValueError('Manifest có trường ngoài định dạng phiên bản 1')
        if manifest['application_id'] != APP or manifest['format'] != 1 or manifest['target'] != TARGET:
            raise ValueError('Sai định dạng, OS, ARM64 hoặc Python 3.11')
        valid_id(manifest['release_id'])
        for field, size in (('version', 64), ('built_at', 64), ('changelog', 16000)):
            if not isinstance(manifest[field], str) or not 0 < len(manifest[field]) <= size:
                raise ValueError('Metadata phiên bản không hợp lệ')
        if datetime.fromisoformat(manifest['built_at'].replace('Z', '+00:00')).tzinfo is None:
            raise ValueError('Build timestamp phải có múi giờ')
        if manifest['compatibility'] != {'updater': 1, 'backend': 1, 'database': SCHEMA, 'models': expected}:
            raise ValueError('Release yêu cầu updater/backend, schema DB hoặc model khác')
        records = manifest['files']
        if not isinstance(records, dict) or set(records) != set(package.namelist()) - {'manifest.json', 'manifest.sig'}:
            raise ValueError('Danh sách payload không khớp manifest')
        if not {'product/backend/main.py', 'product/backend/update_gate.py', 'frontend/index.html',
                'requirements.lock'} <= records.keys() or not any(
            name.startswith('frontend/assets/') and name.endswith('.js') for name in records
        ):
            raise ValueError('Thiếu backend, frontend hoặc dependency lock')
        if package.getinfo('requirements.lock').file_size > META_LIMIT:
            raise ValueError('Dependency lock quá lớn')
        validate_lock(package.read('requirements.lock'))
        seen_bytes = 0
        started = time.monotonic()
        for name, record in records.items():
            entry = package.getinfo(name)
            if (set(record) != {'size', 'sha256'} or type(record['size']) is not int or
                    record['size'] != entry.file_size or not HASH.fullmatch(record['sha256'])):
                raise ValueError('Metadata payload không hợp lệ')
            target = destination / name if destination else None
            hash_value = hashlib.sha256()
            received = 0
            if target:
                target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as stream, (target.open('xb') if target else open_null()) as output:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    received += len(block)
                    seen_bytes += len(block)
                    if rate_limit:
                        time.sleep(max(0, seen_bytes/rate_limit - (time.monotonic()-started)))
                    if received > entry.file_size:
                        raise ValueError('Payload vượt kích thước khai báo')
                    hash_value.update(block)
                    if output:
                        output.write(block)
            if received != entry.file_size or hash_value.hexdigest() != record['sha256']:
                raise ValueError('Hash hoặc kích thước payload sai')
        return manifest


def open_null():
    from contextlib import nullcontext
    return nullcontext()


def build(args):
    files = {'requirements.lock': args.lock}
    for folder, prefix in ((args.source / 'product/backend', 'product/backend'), (args.frontend, 'frontend')):
        for path in folder.rglob('*'):
            name = prefix + '/' + path.relative_to(folder).as_posix()
            if path.is_file() and permitted(name):
                if path.is_symlink():
                    raise ValueError('Payload không hỗ trợ symlink')
                files[name] = path
    for folder in args.wheels:
        for path in folder.glob('*.whl'):
            name = 'wheels/' + path.name
            if not permitted(name) or name in files or path.is_symlink():
                raise ValueError('Tên wheel không hợp lệ hoặc trùng')
            files[name] = path
    validate_lock(args.lock.read_bytes())
    manifest = {
        'format': 1, 'application_id': APP, 'release_id': valid_id(args.release_id),
        'version': args.version, 'built_at': datetime.now(timezone.utc).isoformat(),
        'changelog': args.changelog.read_text(encoding='utf-8-sig'), 'target': TARGET,
        'compatibility': {'updater': 1, 'backend': 1, 'database': SCHEMA, 'models': fingerprint(args.source)},
        'key_id': valid_id(args.key_id),
        'files': {name: {'size': path.stat().st_size, 'sha256': digest(path)} for name, path in files.items()},
    }
    raw = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    sig = signature(args.private_key, raw)
    with zipfile.ZipFile(args.output, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as package:
        package.writestr('manifest.json', raw)
        package.writestr('manifest.sig', sig)
        for name, path in files.items():
            package.write(path, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    pack = subs.add_parser('build')
    for arg in ('source', 'frontend', 'lock', 'private-key', 'changelog', 'output'):
        pack.add_argument('--' + arg, type=Path, required=True)
    for arg in ('release-id', 'version', 'key-id'):
        pack.add_argument('--' + arg, required=True)
    pack.add_argument('--wheels', type=Path, action='append', default=[])
    check = subs.add_parser('verify')
    for arg in ('source', 'keys', 'input'):
        check.add_argument('--' + arg, type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'build':
        build(args)
    else:
        result = verify(args.input, args.keys, fingerprint(args.source))
        print(json.dumps({key: result[key] for key in ('release_id', 'version', 'key_id')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
