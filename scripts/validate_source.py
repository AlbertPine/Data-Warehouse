"""独立扫描原CSV，不调用加工函数，核对样本排行及固定商家日。"""
import csv,json,sys
from collections import defaultdict,Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from warehouse import ROOT,Warehouse

def main():
    wh=Warehouse();daily=Counter();active=defaultdict(set);buy=defaultdict(set);anchor=Counter();au=set();pu=set()
    source=ROOT/'天猫电商用户行为与复购数据/data_format1/data_format1'
    with (source/'user_log_format1.csv').open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            if row['time_stamp'] not in ('0511','0512'):continue
            day=row['time_stamp'];m=int(row['seller_id']);u=int(row['user_id']);daily[day]+=1;active[m].add(u)
            if row['action_type']=='2':buy[m].add(u)
            if m==3828 and day=='0511':
                anchor['event_count']+=1;au.add(u)
                if row['action_type']=='2':pu.add(u)
    anchor.update(active_users=len(au),purchase_users=len(pu))
    db=wh.scalar("SELECT snapshot FROM tmall_control.runs WHERE scope='sample' AND status='published' AND startsWith(snapshot,'tmall_v2_') ORDER BY created DESC LIMIT 1")
    actual=wh.rows(f'SELECT merchant_key,active_users,purchase_users FROM {db}.ads_merchant_period ORDER BY active_users DESC,merchant_key LIMIT 5')
    expected=[dict(merchant_key=m,active_users=len(active[m]),purchase_users=len(buy[m])) for m in sorted(active,key=lambda m:(-len(active[m]),m))[:5]]
    if actual!=expected or sum(daily.values())!=40748 or dict(anchor)!=dict(event_count=272,active_users=184,purchase_users=70):raise ValueError('源CSV独立重算不一致')
    result=dict(daily_source_rows=dict(daily),top5=expected,anchor=dict(anchor),snapshot=db,passed=True)
    (ROOT/'evidence/source_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
