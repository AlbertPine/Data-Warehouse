import argparse
import csv
import hashlib
import json
import os
import time
from collections import Counter
from contextlib import contextmanager
from io import StringIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler
from uuid import uuid4
ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = Path(os.environ.get('TMALL_SOURCE_DIR', str(ROOT / '天猫电商用户行为与复购数据' / 'data_format1' / 'data_format1')))
SOURCES = {'behavior': 'user_log_format1.csv', 'user': 'user_info_format1.csv', 'label': 'train_format1.csv'}

def local_env():
    path = ROOT / '.env'
    values = {}
    if path.exists():
        values.update((line.split('=', 1) for line in path.read_text().splitlines() if '=' in line))
    values.update({k: v for k, v in os.environ.items() if k.startswith('CLICKHOUSE_')})
    return values

class Warehouse:

    def __init__(self, user='warehouse', secret_key='CLICKHOUSE_PASSWORD'):
        cfg = local_env()
        self.url = cfg.get('CLICKHOUSE_URL', 'http://127.0.0.1:18123').rstrip('/')
        self.headers = {'X-ClickHouse-User': user, 'X-ClickHouse-Key': cfg[secret_key]}
        self.user = user
        self.http = build_opener(ProxyHandler({}))

    def query(self, sql, data=None):
        args = {'max_threads': '3', 'max_memory_usage': str(2600000000), 'max_bytes_before_external_group_by': str(256000000), 'max_bytes_before_external_sort': str(256000000)}
        if self.user == 'bi_reader':
            args = {}
        if data is None:
            data = sql.encode('utf-8')
        else:
            args['query'] = sql
        req = Request(self.url + '/?' + urlencode(args), data=data, headers=self.headers)
        try:
            with self.http.open(req, timeout=1200) as response:
                return response.read().decode('utf-8')
        except HTTPError as exc:
            raise RuntimeError(exc.read().decode('utf-8', errors='replace')) from exc

    def rows(self, sql):
        return [json.loads(line) for line in self.query(sql + ' FORMAT JSONEachRow').splitlines()]

    def scalar(self, sql):
        return self.query(sql).strip()

def data_files():
    return {name: SOURCE_DIR / filename for name, filename in SOURCES.items()}

def source_identity():
    manifest = json.loads((ROOT / 'source_manifest.json').read_text(encoding='utf-8-sig'))
    indexed = {x['path']: x for x in manifest}
    selected = {}
    for name, path in data_files().items():
        entry = indexed[path.relative_to(ROOT).as_posix()]
        with path.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        if digest != entry['sha256'] or path.stat().st_size != entry['bytes']:
            raise ValueError(f'源文件与清单不一致: {path.name}')
        selected[name] = digest
    return selected

def iter_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream)
        header = next(reader)
        expected = {SOURCES['behavior']: ['user_id', 'item_id', 'cat_id', 'seller_id', 'brand_id', 'time_stamp', 'action_type'], SOURCES['user']: ['user_id', 'age_range', 'gender'], SOURCES['label']: ['user_id', 'merchant_id', 'label']}[path.name]
        if header != expected:
            raise ValueError(f'源表列名不匹配: {path.name}')
        for row_number, row in enumerate(reader, start=2):
            if len(row) != len(header):
                raise ValueError(f'列数不匹配: {path.name} 第 {row_number} 行')
            yield (row_number, row)

@contextmanager
def scope_lock(scope):
    path = Path(os.environ.get('TMALL_LOCK_DIR', str(ROOT))) / f'.{scope}.lock'
    with path.open('ab') as lock:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
