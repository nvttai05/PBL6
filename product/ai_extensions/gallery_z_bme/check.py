"""AI preflight only: no station, Serial, acquisition or database writes."""
import json
import sys
from product.backend.config import Settings
from . import GalleryZBMEAI


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    adapter=GalleryZBMEAI(Settings.load())
    try:
        status={task:adapter.get_model_status(task) for task in ('REFERENCE','IDENTIFICATION','COFFEE')}
        print(json.dumps(status,ensure_ascii=False,indent=2))
        return 0 if all(item['status']=='READY' for item in status.values()) else 1
    finally:adapter.close()


if __name__=='__main__':raise SystemExit(main())
