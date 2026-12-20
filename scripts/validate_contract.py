"""验证期间去重、发布回退、代码摘要敏感性及相同口径性能。"""
import json,statistics,sys,time,tempfile,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from warehouse import ROOT,Warehouse
from warehouse_core import pipeline
from warehouse_core.publication import publish_snapshot

def main():
    wh=Warehouse();db=wh.scalar("SELECT snapshot FROM tmall_control.runs WHERE scope='full' AND status='published' AND startsWith(snapshot,'tmall_v2_') ORDER BY created DESC LIMIT 1")
    direct=wh.rows(f"SELECT uniqExact(user_key) uv FROM {db}.dwd_behavior WHERE merchant_key=3828 AND startsWith(mmdd,'05')")[0]['uv']
    month=wh.rows('SELECT active_users FROM tmall_ads.merchant_month WHERE merchant_key=3828 AND month=5')[0]['active_users']
    if direct!=month:raise ValueError('月活跃不一致')
    du=wh.scalar(f"SELECT uniqExact(user_key) FROM {db}.dwd_behavior WHERE mmdd IN ('0511','0512')")
    au=wh.scalar("SELECT uniqExact(user_key) FROM tmall_ads.user_activity WHERE mmdd IN ('0511','0512')")
    if du!=au:raise ValueError('用户分类期间去重不一致')
    before=wh.rows("SELECT name,create_table_query FROM system.tables WHERE database='tmall_ads' ORDER BY name")
    try:publish_snapshot(wh,dict(scope='full',snapshot=db),(pipeline.VIEWS[0],'__missing_source_for_rollback_test'))
    except RuntimeError:pass
    else:raise ValueError('发布故障未触发')
    after=wh.rows("SELECT name,create_table_query FROM system.tables WHERE database='tmall_ads' ORDER BY name")
    if before!=after:raise ValueError('发布失败未完整恢复')
    bi=Warehouse('bi_reader','CLICKHOUSE_BI_PASSWORD')
    if bi.scalar("SELECT active_users FROM tmall_ads.merchant_day WHERE merchant_key=3828 AND mmdd='0511'")!='184':raise ValueError('回退后BI查询失败')
    # 在临时代码副本内修改SQL，不改活动运行的项目文件。
    with tempfile.TemporaryDirectory(dir=ROOT/'.build') as temp:
        probe=Path(temp)
        for f in [ROOT/'warehouse.py',*list((ROOT/'warehouse_core').glob('*.py')),*list((ROOT/'sql').glob('0*.sql')),*list((ROOT/'config').glob('*.json'))]:
            dest=probe/f.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,dest)
        old=pipeline.ROOT
        try:
            pipeline.ROOT=probe;a=pipeline.fingerprint();sql=probe/'sql/05_ads.sql';sql.write_bytes(sql.read_bytes()+b'\n-- version sensitivity probe\n');b=pipeline.fingerprint()
        finally:pipeline.ROOT=old
    if a==b:raise ValueError('SQL变更未改变版本摘要')
    timings={k:[] for k in ('detail','summary')};queries={
      'detail':f'SELECT merchant_key,uniqExact(user_key) uv FROM {db}.dwd_behavior GROUP BY merchant_key ORDER BY merchant_key',
      'summary':f'SELECT merchant_key,uniqExact(user_key) uv FROM {db}.dws_merchant_user_day GROUP BY merchant_key ORDER BY merchant_key'}
    answers={}
    for turn in range(4):
        for key in (list(queries) if turn%2==0 else list(reversed(queries))):
            start=time.perf_counter();answers[key]=wh.rows(queries[key]);elapsed=round((time.perf_counter()-start)*1000,1)
            if turn:timings[key].append(elapsed)
    if answers['detail']!=answers['summary']:raise ValueError('性能对比口径不一致')
    result=dict(snapshot=db,month_uv=month,user_period_uv=int(du),publication_rollback=True,sql_fingerprint_sensitive=True,
       benchmark=dict(merchants=len(answers['detail']),warmup=1,samples=3,measure='所有商家全期精确去重人数',
         timings={k:dict(samples_ms=v,median_ms=statistics.median(v)) for k,v in timings.items()}),passed=True)
    (ROOT/'evidence/contracts.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
