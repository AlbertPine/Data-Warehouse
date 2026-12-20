"""对已验收的最新全量快照执行可回退发布。"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from warehouse_core.io import Warehouse
from warehouse_core.pipeline import VIEWS
from warehouse_core.publication import publish_snapshot
if __name__=='__main__':
    wh=Warehouse()
    snapshot=wh.scalar("SELECT snapshot FROM tmall_control.runs WHERE scope='full' AND status='published' AND startsWith(snapshot,'tmall_v2_') ORDER BY created DESC LIMIT 1")
    if not snapshot:raise RuntimeError('需要已验收的新版全量快照')
    publish_snapshot(wh,dict(scope='full',snapshot=snapshot),VIEWS)
    print('已发布全量ADS：'+snapshot)
