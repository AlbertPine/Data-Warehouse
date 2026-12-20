"""导出实际逻辑列、存储结构和可查询物理文件证据。"""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from warehouse import ROOT,Warehouse

def main():
    wh=Warehouse()
    db=wh.scalar("SELECT snapshot FROM tmall_control.runs WHERE startsWith(snapshot,'tmall_v2_') AND status='published' ORDER BY created DESC LIMIT 1")
    if not db:raise RuntimeError('需要一个已验收的新版快照')
    tables=wh.rows(f"SELECT name,engine,partition_key,sorting_key FROM system.tables WHERE database='{db}' ORDER BY name")
    info=[]
    for table in tables:
        info.append({**table,'columns':wh.rows(f"DESCRIBE TABLE {db}.{table['name']}")})
    parts=wh.rows(f"SELECT table,partition,name,rows,bytes_on_disk,path FROM system.parts WHERE active AND database='{db}' ORDER BY table,partition LIMIT 50")
    evidence=dict(snapshot=db,objects=info,parts=parts)
    (ROOT/'evidence/schema.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    keys={'dwd_behavior':'source_file + source_row','dwd_repeat_label':'user_key + merchant_key',
          'dws_merchant_user_day':'merchant_key + user_key + day_seq','dws_category_brand_day':'merchant_key + day_seq + category_key + brand_key',
          'dws_user_day':'user_key + day_seq','dws_merchant_return_7d':'merchant_key + day_seq','dws_return_7d_bucket':'bucket + merchant_key + day_seq'}
    lines=['# 实际逻辑表设计','\n本清单从已验收快照实际DESCRIBE生成。逻辑唯一性由质量规则检查；sorting_key是物理排序，不代表强制唯一约束。\n']
    for t in info:
        name=t['name'];lines+=['## '+name, '\n引擎：'+t['engine']+'；排序：`'+t['sorting_key']+'`；分区：`'+t['partition_key']+'`。\n']
        if name in keys:lines+=['逻辑记录键：`'+keys[name]+'`。\n']
        if name.startswith('dim_'):lines+=['维度业务编号为逻辑唯一键；业务属性以实际列为准。\n']
        lines+=['| 列 | 类型 | 默认表达式 |','|---|---|---|']
        lines += ['| '+c['name']+' | '+c['type']+' | '+c.get('default_expression','').replace('|','\\|')+' |' for c in t['columns']]
        lines+=['']
    (ROOT/'docs/逻辑表设计.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(dict(snapshot=db,objects=len(info),physical=sum(t['engine']!='View' for t in tables)),ensure_ascii=False))

if __name__=='__main__':main()
