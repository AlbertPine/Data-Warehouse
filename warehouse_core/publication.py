"""短维护窗口内切换ADS，失败恢复原定义再开放BI查询。"""
import re
from .io import Warehouse, local_env

def publish_snapshot(wh, c, names):
    db = c['snapshot']
    channel = 'tmall_ads' if c['scope'] == 'full' else 'tmall_sample_ads'
    secret = local_env()['CLICKHOUSE_BI_PASSWORD']
    if not re.fullmatch('[A-Za-z0-9]+', secret):
        raise ValueError('BI密码须为随机字母数字')
    wh.query(f"CREATE USER IF NOT EXISTS bi_reader IDENTIFIED WITH sha256_password BY '{secret}' SETTINGS readonly=1")
    wh.query(f"ALTER USER bi_reader IDENTIFIED WITH sha256_password BY '{secret}'")
    wh.query(f'CREATE DATABASE IF NOT EXISTS {channel}')
    old = {r['name']: r['create_table_query'] for r in wh.rows(f"SELECT name,create_table_query FROM system.tables WHERE database='{channel}'")}
    previous = wh.scalar(f"SELECT snapshot FROM tmall_control.releases WHERE scope='{c['scope']}' AND status='success' ORDER BY created DESC LIMIT 1")
    wh.query(f'REVOKE SELECT ON {channel}.* FROM bi_reader')
    try:
        for name in names:
            wh.query(f'CREATE OR REPLACE VIEW {channel}.{name} DEFINER=CURRENT_USER SQL SECURITY DEFINER AS SELECT * FROM {db}.ads_{name}')
        for name in names:
            wh.scalar(f'SELECT * FROM {channel}.{name} LIMIT 1')
        wh.query(f'GRANT SELECT ON {channel}.* TO bi_reader')
    except Exception:
        for name in names:
            wh.query(f'DROP VIEW IF EXISTS {channel}.{name}')
            if name in old:
                wh.query(old[name])
        wh.query(f'GRANT SELECT ON {channel}.* TO bi_reader')
        raise
    from .pipeline import insert_json
    insert_json(wh, 'tmall_control.releases', [dict(scope=c['scope'], snapshot=db, previous=previous, status='success')])
