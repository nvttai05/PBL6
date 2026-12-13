"""Preflight AI only; never opens station or Serial."""
import json
import sys

from product.backend.config import Settings
from . import LegacyModelsAI


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    adapter = LegacyModelsAI(Settings.load())
    try:
        statuses = {task:adapter.get_model_status(task) for task in ('REFERENCE','VERIFICATION','IDENTIFICATION','COFFEE')}
        print(json.dumps(statuses, ensure_ascii=False, indent=2))
        return 0 if all(x['status']=='READY' for x in statuses.values()) else 1
    finally:
        adapter.close()


if __name__ == '__main__':
    raise SystemExit(main())
