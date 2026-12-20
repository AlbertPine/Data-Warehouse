"""在本机生成凭据；已有.env原样保留，不输出密码。"""
import os
import secrets
from pathlib import Path

def main():
    path=Path(__file__).resolve().parents[1]/'.env'
    keys=('CLICKHOUSE_PASSWORD','CLICKHOUSE_BI_PASSWORD','SUPERSET_DB_PASSWORD','SUPERSET_SECRET_KEY','SUPERSET_ADMIN_PASSWORD')
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        print('已有.env，继续使用原凭据')
        return
    with os.fdopen(fd,'w',encoding='ascii') as f:
        f.write('\n'.join(key+'='+secrets.token_hex(24) for key in keys)+'\n')
    print('本机.env已创建，请妥善保存，不提交Git')

if __name__=='__main__':main()
