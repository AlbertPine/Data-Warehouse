"""仅回收未验收、无视图引用且最新阶段为failed的本版本快照。默认只列清单。"""
import argparse,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from warehouse import ROOT,Warehouse
from warehouse_core.pipeline import insert_json

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args();wh=Warehouse()
    published={r['snapshot'] for r in wh.rows("SELECT DISTINCT snapshot FROM tmall_control.runs WHERE status='published'")}
    live={r['name'] for r in wh.rows("SELECT name FROM system.databases WHERE startsWith(name,'tmall_v2_')")}
    definitions=wh.rows("SELECT database,create_table_query FROM system.tables WHERE engine='View'")
    status=wh.rows("SELECT snapshot,argMax(status,created) status,argMax(batch,created) batch,argMax(scope,created) scope FROM tmall_control.stage_events GROUP BY snapshot")
    eligible=[]
    for row in status:
        db=row['snapshot']
        if db not in live or db in published or row['status']!='failed':continue
        if not re.fullmatch(r'tmall_v2_(sample|full)_[a-f0-9]{20}_[a-f0-9]{8}',db):continue
        if any(x['database']!=db and db in x['create_table_query'] for x in definitions):continue
        eligible.append(row)
    removed=[]
    if args.apply:
        for row in eligible:
            wh.query('DROP DATABASE '+row['snapshot']+' SYNC');removed.append(row['snapshot'])
            insert_json(wh,'tmall_control.stage_events',[dict(**{k:row[k] for k in ('snapshot','batch','scope')},stage='cleanup',status='removed',code_sha='',detail='未验收且无外部视图引用的失败快照')])
    report=dict(eligible=[x['snapshot'] for x in eligible],removed=removed,published_preserved=len(published))
    if args.apply:(ROOT/'evidence/cleanup.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
