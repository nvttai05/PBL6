import argparse
import getpass
import os
import sys

from sqlalchemy import select

from .config import Settings
from .database import make_engine, migrate, sessions
from .models import SystemLog, User
from .schemas import Registration
from .security import passwords


def bootstrap_admin(settings, username, display_name, password):
    data = Registration(username=username, display_name=display_name, password=password)
    engine = make_engine(settings.database_path)
    try:
        with sessions(engine)() as db:
            existing = db.scalar(select(User).where(User.username == data.username))
            if existing:
                raise ValueError("Tài khoản đã tồn tại; không đổi quyền hoặc ghi đè mật khẩu")
            user = User(username=data.username, display_name=data.display_name,
                        password_hash=passwords.hash(data.password), role="ADMIN", status="ACTIVE")
            db.add(user)
            db.flush()
            db.add(SystemLog(actor_id=user.id, action="ADMIN_BOOTSTRAPPED", message="Tạo quản trị viên bằng CLI cục bộ"))
            db.commit()
    finally:
        engine.dispose()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="RoboNose product local administration")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("migrate")
    admin = sub.add_parser("create-admin")
    admin.add_argument("--username", required=True)
    admin.add_argument("--display-name", default="Quản trị viên")
    sub.add_parser("serve")
    sub.add_parser('backup')
    restore = sub.add_parser('restore')
    restore.add_argument('--archive', required=True)
    restore.add_argument('--destination', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    settings = Settings.load()
    if args.action == "migrate":
        migrate(settings.database_path)
        print("Migration complete; existing records preserved.")
    elif args.action == "create-admin":
        password = getpass.getpass("Password (10-128 characters): ")
        repeated = getpass.getpass("Repeat password: ")
        if password != repeated:
            parser.error("Passwords do not match")
        try:
            bootstrap_admin(settings, args.username, args.display_name, password)
        except ValueError as error:
            parser.error(str(error))
        print("Admin created. No password was written to logs.")
    elif args.action == 'backup':
        from robonose_s3.storage_layout import DatasetLease
        from .services.backup import create_backup
        with DatasetLease(settings.database_path.parent / 'station-owner'):
            print(create_backup(settings))
    elif args.action == 'restore':
        from .services.backup import restore_backup
        print(restore_backup(args.archive, args.destination))
    else:
        import uvicorn
        from .main import create_app
        # Object instance, single worker, no reload: no duplicate application owner.
        uvicorn.run(create_app(settings), host=settings.host, port=settings.port, workers=1,
                    proxy_headers=bool(settings.trusted_proxy_ips),
                    forwarded_allow_ips=",".join(settings.trusted_proxy_ips),
                    access_log=False)


if __name__ == "__main__":
    main()
