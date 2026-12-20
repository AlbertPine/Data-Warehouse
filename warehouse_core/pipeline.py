"""固定源版本的离线数仓；阶段成功才记账，失败重试重建本阶段。"""
import argparse
import csv
import hashlib
import json
import os
import re
import time
import sys
from io import StringIO
from pathlib import Path
from uuid import uuid4
from .io import ROOT, Warehouse, data_files, iter_rows, scope_lock, source_identity
STAGES = ('preflight', 'ods', 'model', 'detail_check', 'dws', 'ads', 'quality', 'publish', 'verify')
VIEWS = ('merchant_period', 'merchant_day', 'merchant_month', 'category_brand_day', 'user_age_day', 'user_activity', 'repeat_sample', 'merchant_return_7d', 'behavior_detail', 'kpi_scorecard')
EXPECTED = {'behavior': 54925330, 'user': 424170, 'label': 260864}
ODS_COLUMNS = {'behavior': 'source_row,user_id,item_id,cat_id,seller_id,brand_id,time_stamp,action_type', 'user': 'source_row,user_id,age_range,gender', 'label': 'source_row,user_id,merchant_id,label'}

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)

def fingerprint():
    files = [ROOT / 'warehouse.py', *sorted((ROOT / 'warehouse_core').glob('*.py')), *sorted((ROOT / 'sql').glob('0*.sql')), *sorted((ROOT / 'config').glob('*.json'))]
    return hashlib.sha256(b''.join((p.relative_to(ROOT).as_posix().encode() + b'\x00' + p.read_bytes() for p in files))).hexdigest()

def insert_json(wh, table, rows):
    if rows:
        wh.query(f'INSERT INTO {table} FORMAT JSONEachRow', ('\n'.join((json.dumps(x, ensure_ascii=False, allow_nan=False) for x in rows)) + '\n').encode())

def control(wh):
    wh.query('CREATE DATABASE IF NOT EXISTS tmall_control')
    for table, columns, order in [('runs', 'batch String,scope String,snapshot String,status String', 'batch,created'), ('stage_events', 'batch String,scope String,snapshot String,stage String,status String,code_sha String,detail String', 'batch,created'), ('quality_results', 'batch String,snapshot String,check_name String,severity String,actual String,expected String,passed UInt8', 'batch,created,check_name'), ('releases', 'scope String,snapshot String,previous String,status String', 'scope,created')]:
        wh.query(f'CREATE TABLE IF NOT EXISTS tmall_control.{table} ({columns},created DateTime64(3) DEFAULT now64(3)) ENGINE=MergeTree ORDER BY({order})')

def event(wh, c, stage, status, detail=''):
    insert_json(wh, 'tmall_control.stage_events', [dict(batch=c['batch'], scope=c['scope'], snapshot=c['snapshot'], stage=stage, status=status, code_sha=c['code_sha'], detail=detail)])

def script(wh, c, name):
    for stmt in re.split('(?m)^-- @statement\\s*$', (ROOT / 'sql' / name).read_text(encoding='utf-8-sig')):
        if stmt.strip():
            wh.query(stmt.format(db=c['snapshot'], batch=c['batch'], loaded_end=c['loaded_end']).strip().rstrip(';'))

def reset(wh, c, prefixes):
    db = c['snapshot']
    if not re.fullmatch('tmall_v2_(sample|full)_[a-f0-9]{20}_[a-f0-9]{8}', db):
        raise ValueError('拒绝修改非本版本快照')
    for row in wh.rows(f"SELECT name FROM system.tables WHERE database='{db}'"):
        if any((row['name'].startswith(p) for p in prefixes)):
            wh.query(f"DROP TABLE {db}.`{row['name']}`")

def preflight(wh, args, path):
    hashes = source_identity()
    code = fingerprint()
    batch = hashlib.sha256(json.dumps([hashes, args.scope, args.purpose, code], sort_keys=True).encode()).hexdigest()[:20]
    if path.exists():
        old = json.loads(path.read_text(encoding='utf-8'))
        if old.get('batch') == batch and wh.scalar(f"EXISTS DATABASE {old['snapshot']}") == '1':
            old['resumed'] = True
            old['reused'] = 'quality' in old.get('completed', [])
            save(path, old)
            return old
    previous = wh.scalar(f"SELECT snapshot FROM tmall_control.runs WHERE batch='{batch}' AND status='published' ORDER BY created DESC LIMIT 1")
    db = previous or f'tmall_v2_{args.scope}_{batch}_{uuid4().hex[:8]}'
    c = dict(batch=batch, scope=args.scope, purpose=args.purpose, code_sha=code, hashes=hashes, snapshot=db, loaded_end=2 if args.scope == 'sample' else 185, expected={**EXPECTED, 'behavior': 40748 if args.scope == 'sample' else EXPECTED['behavior']}, completed=list(STAGES[1:6]) if previous else [], reused=bool(previous), began=time.time(), source_url='https://tianchi.aliyun.com/dataset/42')
    wh.query(f'CREATE DATABASE IF NOT EXISTS {db}')
    event(wh, c, 'preflight', 'success', '源文件大小和SHA-256通过')
    save(path, c)
    return c

def ods(wh, c):
    reset(wh, c, ('ods_',))
    script(wh, c, '01_ods.sql')
    loaded = {}
    for kind, path in data_files().items():
        count = 0
        buf = StringIO(newline='')
        writer = csv.writer(buf, lineterminator='\n')
        for line, row in iter_rows(path):
            if c['scope'] == 'sample' and kind == 'behavior' and (row[5] not in ('0511', '0512')):
                continue
            writer.writerow([line, *row])
            count += 1
            if count % 50000 == 0:
                wh.query(f"INSERT INTO {c['snapshot']}.ods_{kind} ({ODS_COLUMNS[kind]}) FORMAT CSV", buf.getvalue().encode())
                buf.seek(0)
                buf.truncate(0)
                if count % 5000000 == 0:
                    print(f'{kind}: {count:,}', flush=True)
        if buf.tell():
            wh.query(f"INSERT INTO {c['snapshot']}.ods_{kind} ({ODS_COLUMNS[kind]}) FORMAT CSV", buf.getvalue().encode())
        loaded[kind] = count
        if count != c['expected'][kind]:
            raise ValueError(f'{kind}源记录数与清单不符: {count}')
        print(f'ODS {kind}: {count:,}', flush=True)
    c['loaded'] = loaded

def model(wh, c):
    reset(wh, c, ('dim_', 'dwd_'))
    script(wh, c, '02_model.sql')

def check(wh, c, name, actual, expected, severity='error'):
    passed = actual == expected
    insert_json(wh, 'tmall_control.quality_results', [dict(batch=c['batch'], snapshot=c['snapshot'], check_name=name, severity=severity, actual=str(actual), expected=str(expected), passed=int(passed))])
    if not passed and severity == 'error':
        raise ValueError(f'{name}: actual={actual}, expected={expected}')

def detail_check(wh, c):
    db = c['snapshot']
    for kind, n in c['expected'].items():
        check(wh, c, f'ods_{kind}_count', int(wh.scalar(f'SELECT count() FROM {db}.ods_{kind}')), n)
    valid = int(wh.scalar(f'SELECT count() FROM {db}.dwd_behavior'))
    q = int(wh.scalar(f'SELECT count() FROM {db}.dwd_behavior_quarantine'))
    check(wh, c, 'behavior_balance', valid + q, c['expected']['behavior'])
    check(wh, c, 'quarantine_count', q, 0 if c['scope'] == 'sample' else 46)
    for t, key in [('dim_user', 'user_key'), ('dim_merchant', 'merchant_key'), ('dim_day', 'day_seq'), ('dim_action', 'action_key'), ('dim_item', 'item_key'), ('dim_category', 'category_key'), ('dim_brand', 'brand_key'), ('dwd_repeat_label', 'tuple(user_key,merchant_key)')]:
        check(wh, c, t + '_unique', int(wh.scalar(f'SELECT count()-uniqExact({key}) FROM {db}.{t}')), 0)
    check(wh, c, 'profile_count', int(wh.scalar(f'SELECT count() FROM {db}.dim_user')), EXPECTED['user'])
    for fact, dims in [('dwd_behavior', ('user', 'merchant', 'item', 'category', 'brand')), ('dwd_repeat_label', ('user', 'merchant'))]:
        for dim in dims:
            check(wh, c, f'{fact}_{dim}_orphan', int(wh.scalar(f'SELECT count() FROM {db}.{fact} b LEFT ANTI JOIN {db}.dim_{dim} d USING({dim}_key)')), 0)
    lab = wh.rows(f'SELECT count() pairs,sum(repeated) positive FROM {db}.dwd_repeat_label')[0]
    check(wh, c, 'label_pairs', int(lab['pairs']), 260864)
    check(wh, c, 'label_positive', int(lab['positive']), 15952)
    check(wh, c, 'peak_day_offset', int(wh.scalar(f"SELECT days_to_peak FROM {db}.dim_day WHERE mmdd='1111'")), 0)
    c['coverage'] = wh.rows(f'SELECT mmdd,action_key,count() log_rows FROM {db}.dwd_behavior GROUP BY mmdd,action_key ORDER BY mmdd,action_key')
    check(wh, c, 'early_clicks_observed', sum((int(x['log_rows']) for x in c['coverage'] if x['mmdd'] < '0520' and x['action_key'] == 0)), 0, 'info')

def dws(wh, c):
    reset(wh, c, ('dws_',))
    script(wh, c, '03_dws.sql')
    if c['scope'] == 'full':
        sql = (ROOT / 'sql/04_return_bucket.sql').read_text(encoding='utf-8')
        for bucket in range(16):
            wh.query(sql.format(db=c['snapshot'], bucket=bucket, loaded_end=c['loaded_end']))
            print(f'回访分桶 {bucket + 1}/16', flush=True)
    wh.query(f"CREATE TABLE {c['snapshot']}.dws_merchant_return_7d ENGINE=MergeTree ORDER BY (merchant_key,day_seq) AS SELECT merchant_key,day_seq,sum(eligible_users) eligible_users,sum(returned_users) returned_users FROM {c['snapshot']}.dws_return_7d_bucket GROUP BY merchant_key,day_seq")

def scorecards(wh, c):
    cfg = json.loads((ROOT / 'config/kpi.json').read_text(encoding='utf-8'))
    db = c['snapshot']

    def period(bounds):
        lo, hi = bounds
        return {int(r['merchant_key']): r for r in wh.rows(f'SELECT merchant_key,uniqExact(user_key) active,uniqExactIf(user_key,purchased=1) purchase FROM {db}.dws_merchant_user_day WHERE day_seq BETWEEN {int(lo)} AND {int(hi)} GROUP BY merchant_key')}

    def ret(bounds):
        lo, hi = bounds
        return {int(r['merchant_key']): r for r in wh.rows(f'SELECT merchant_key,sum(eligible_users) eligible,sum(returned_users) returned FROM {db}.dws_merchant_return_7d WHERE day_seq BETWEEN {int(lo)} AND {int(hi)} GROUP BY merchant_key')}
    cur, prior = (period(cfg['active_period']), period(cfg['active_baseline']))
    rc, rp = (ret(cfg['return_period']), ret(cfg['return_baseline']))
    labels = {int(r['merchant_key']): r for r in wh.rows(f'SELECT * FROM {db}.dws_merchant_repeat')}
    rows = []
    ratio = lambda n, d: n / d if d else None
    for mid in sorted(set(cur) | set(labels)):
        a = cur.get(mid, {})
        p = prior.get(mid, {})
        r = rc.get(mid, {})
        pr = rp.get(mid, {})
        l = labels.get(mid, {})
        specs = [('active', '期间活跃用户数', int(a.get('active', 0)), None, float(p['active']) if p else None, '大促前30日', '增长率'), ('purchase', '期间购买用户占比', int(a.get('purchase', 0)), int(a.get('active', 0)), ratio(p.get('purchase', 0), p.get('active', 0)), '大促前30日', '百分点'), ('return7', '7日回访率', int(r.get('returned', 0)), int(r.get('eligible', 0)), ratio(pr.get('returned', 0), pr.get('eligible', 0)), '末段30个完整起算日', '百分点'), ('repeat', '标签样本复购比例', int(l.get('positive_pairs', 0)), int(l.get('labeled_pairs', 0)), 15952 / 260864, '全训练标签样本', '仅参考')]
        for key, name, num, den, baseline, period_name, unit in specs:
            value = (float(num) if key == 'active' else ratio(num, den)) if c['scope'] == 'full' or key == 'repeat' else None
            target = None if key == 'repeat' or value is None else cfg['overrides'].get(str(mid), {}).get(key, baseline)
            status = '仅作参考' if key == 'repeat' else '样本窗口不足' if c['scope'] == 'sample' else '无数据' if value is None else '未设定' if target is None else '达到' if value >= target else '未达到'
            change = None if value is None or baseline is None or key == 'repeat' else ratio(value - baseline, baseline) if key == 'active' else (value - baseline) * 100
            rows.append(dict(merchant_key=mid, metric=name, period=period_name, numerator=num, denominator=den, value=value, baseline=baseline, target=target, status=status, change=change, trend_unit=unit, target_note='全样本参考，非平台总体' if key == 'repeat' else cfg['target_type'] + '；' + cfg['target_rule'], owner=cfg['owners'][key], release_id=db))
    insert_json(wh, f'{db}.ads_kpi_scorecard', rows)

def ads(wh, c):
    reset(wh, c, ('ads_',))
    script(wh, c, '05_ads.sql')
    scorecards(wh, c)

def quality(wh, c):
    detail_check(wh, c)
    db = c['snapshot']
    direct_uv = wh.scalar(f"SELECT uniqExact(user_key) FROM {db}.dwd_behavior WHERE mmdd IN ('0511','0512')")
    exposed_uv = wh.scalar(f"SELECT uniqExact(user_key) FROM {db}.ads_user_activity WHERE mmdd IN ('0511','0512')")
    check(wh, c, 'user_activity_column_contract', exposed_uv, direct_uv)
    db = c['snapshot']
    n = int(wh.scalar(f'SELECT count() FROM {db}.dwd_behavior'))
    for t in ('dws_merchant_user_day', 'dws_category_brand_day', 'dws_user_day', 'ads_merchant_day'):
        check(wh, c, t + '_log_balance', int(wh.scalar(f'SELECT sum(event_count) FROM {db}.{t}')), n)
    for t, keys in [('dws_merchant_user_day', 'merchant_key,user_key,day_seq'), ('dws_merchant_return_7d', 'merchant_key,day_seq')]:
        check(wh, c, t + '_grain', int(wh.scalar(f'SELECT count() FROM (SELECT {keys} FROM {db}.{t} GROUP BY {keys} HAVING count()>1)')), 0)
    check(wh, c, 'dwd_source_record_unique', int(wh.scalar(f'SELECT count() FROM (SELECT source_row FROM {db}.dwd_behavior GROUP BY source_row HAVING count()>1 LIMIT 1)')), 0)
    direct = wh.rows(f"SELECT count() event_count,uniqExact(user_key) active_users,uniqExactIf(user_key,action_key=2) purchase_users FROM {db}.dwd_behavior WHERE merchant_key=3828 AND mmdd='0511'")[0]
    for key, value in dict(event_count=272, active_users=184, purchase_users=70).items():
        check(wh, c, 'anchor_' + key, int(direct[key]), value)
    check(wh, c, 'category_merchant_filter', int(wh.scalar(f"SELECT sum(event_count) FROM {db}.ads_category_brand_day WHERE merchant_key=3828 AND mmdd='0511'")), 272)
    if c['scope'] == 'full':
        for day in (1, 178):
            detail = wh.rows(f'SELECT countIf(anchor) eligible_users,countIf(anchor AND later) returned_users FROM (SELECT user_key,max(day_seq={day}) anchor,max(day_seq>{day}) later FROM {db}.dwd_behavior WHERE merchant_key=3828 AND day_seq BETWEEN {day} AND {day + 7} GROUP BY user_key)')[0]
            summary = wh.rows(f'SELECT eligible_users,returned_users FROM {db}.dws_merchant_return_7d WHERE merchant_key=3828 AND day_seq={day}')[0]
            check(wh, c, f'return_day_{day}', detail, summary)
        check(wh, c, 'return_last_anchor', int(wh.scalar(f'SELECT max(day_seq) FROM {db}.dws_merchant_return_7d')), 178)
    else:
        check(wh, c, 'sample_no_complete_7d', int(wh.scalar(f'SELECT count() FROM {db}.dws_merchant_return_7d')), 0)
    check(wh, c, 'return_bounds', int(wh.scalar(f'SELECT count() FROM {db}.dws_merchant_return_7d WHERE returned_users>eligible_users')), 0)
    if not c.get('reused'):
        insert_json(wh, 'tmall_control.runs', [dict(batch=c['batch'], scope=c['scope'], snapshot=db, status='published')])

def publish(wh, c):
    from .publication import publish_snapshot
    publish_snapshot(wh, c, VIEWS)

def verify(wh, c):
    channel = 'tmall_ads' if c['scope'] == 'full' else 'tmall_sample_ads'
    bi = Warehouse('bi_reader', 'CLICKHOUSE_BI_PASSWORD')
    for name in VIEWS:
        bi.scalar(f'SELECT * FROM {channel}.{name} LIMIT 1')
    try:
        bi.scalar(f"SELECT count() FROM {c['snapshot']}.ods_behavior")
    except RuntimeError as e:
        if 'ACCESS_DENIED' not in str(e):
            raise
    else:
        raise ValueError('BI角色意外获得ODS权限')
    c['bi_channel'] = channel
FUNCTIONS = dict(ods=ods, model=model, detail_check=detail_check, dws=dws, ads=ads, quality=quality, publish=publish, verify=verify)

def result(wh, c):
    db = c['snapshot']
    counts = {t: int(wh.scalar(f'SELECT count() FROM {db}.{t}')) for t in ('ods_behavior', 'ods_user', 'ods_label', 'dwd_behavior', 'dwd_behavior_quarantine', 'dwd_repeat_label', 'dws_merchant_user_day', 'dws_merchant_return_7d')}
    return dict(scope=c['scope'], batch=c['batch'], snapshot=db, code_sha=c['code_sha'], reused=c.get('reused', False), resumed=c.get('resumed', False), counts=counts, seconds=round(time.time() - c['began'], 2), clickhouse_version=wh.scalar('SELECT version()'), completed=c['completed'], anchor=wh.rows(f"SELECT * FROM {db}.ads_merchant_day WHERE merchant_key=3828 AND mmdd='0511'")[0], kpi=wh.rows(f'SELECT * FROM {db}.ads_kpi_scorecard WHERE merchant_key=3828 ORDER BY metric'))

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='天猫电商数仓分阶段入口')
    parser.add_argument('--scope', choices=['sample', 'full'], default='sample')
    parser.add_argument('--purpose', choices=['normal', 'recovery'], default='normal')
    parser.add_argument('--stage', choices=['all', *STAGES], default='all')
    parser.add_argument('--context', type=Path)
    parser.add_argument('--run-key', default=os.environ.get('TMALL_RUN_KEY', ''))
    parser.add_argument('--fail-after-ods', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.fail_after_ods and (args.scope != 'sample' or args.purpose != 'recovery'):
        parser.error('故障注入仅用于样本恢复演示')
    state = Path(os.environ.get('TMALL_STATE_DIR', str(ROOT / '.build/runs')))
    key = hashlib.sha256(args.run_key.encode()).hexdigest()[:20] if args.run_key else args.scope + '_' + args.purpose
    path = args.context or state / (key + '.json')
    wh = Warehouse()
    control(wh)
    c = None
    with scope_lock(args.scope):
        for stage in STAGES if args.stage == 'all' else (args.stage,):
            if stage == 'preflight':
                c = preflight(wh, args, path)
                print(json.dumps(dict(stage=stage, snapshot=c['snapshot'], batch=c['batch']), ensure_ascii=False), flush=True)
                continue
            if c is None:
                if not path.exists():
                    raise ValueError('请先执行preflight')
                c = json.loads(path.read_text(encoding='utf-8'))
            if c['code_sha'] != fingerprint() or c['scope'] != args.scope:
                raise ValueError('阶段之间加工代码或范围改变，请重新执行preflight')
            if any((s not in c['completed'] for s in STAGES[1:STAGES.index(stage)])):
                raise ValueError('上游阶段尚未成功')
            if stage in c['completed'] and stage not in ('detail_check', 'quality', 'publish', 'verify'):
                print(stage + ': 复用成功阶段', flush=True)
                continue
            event(wh, c, stage, 'running')
            try:
                if stage == 'model' and args.fail_after_ods and (not c.get('fault_injected')):
                    c['fault_injected'] = True
                    save(path, c)
                    raise RuntimeError('演示故障：ODS完成，模型阶段首次失败，重试可恢复')
                FUNCTIONS[stage](wh, c)
                if stage not in c['completed']:
                    c['completed'].append(stage)
                event(wh, c, stage, 'success')
                save(path, c)
                print(stage + ': success', flush=True)
            except Exception as e:
                event(wh, c, stage, 'failed', str(e)[:1000])
                save(path, c)
                raise
        if args.stage in ('all', 'verify'):
            out = result(wh, c)
            save(args.output or ROOT / 'outputs' / f'{args.scope}.json', out)
            print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
if __name__ == '__main__':
    main()
