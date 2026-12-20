"""Record recovery after an operator has restored and checked the selected release."""
import argparse
import fcntl
import json
import os
from pathlib import Path

from product.backend.update_gate import admission, synced_flag
from product_updater.manager import Manager, atomic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config',type=Path)
    parser.add_argument('--release',required=True)
    parser.add_argument('--confirm-off',action='store_true',required=True)
    args=parser.parse_args()
    os.umask(0o077)
    manager=Manager(json.loads(args.config.read_bytes()))
    with (manager.root/'updater.lock').open('a+b') as worker:
        fcntl.flock(worker,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with admission(manager.root,exclusive=True):
            job=next((record for record in manager.records() if record['state']=='RECOVERY_REQUIRED'),None)
            if not job or manager.current()!=args.release:
                raise SystemExit('Recovery job or release does not match')
            if not (manager.root/'maintenance').exists():
                raise SystemExit('Maintenance gate is missing')
            manager.healthy(args.release)
            atomic(manager.root/'stable.json',{'current':args.release,'previous':None})
            manager.write(job,'ROLLED_BACK',message='Release được xác minh sau phục hồi thủ công')
            synced_flag(manager.root,'maintenance',False)


if __name__=='__main__':
    main()
