from datetime import datetime, timezone, timedelta

from airflow.sdk import DAG, Param
from airflow.providers.standard.operators.bash import BashOperator

with DAG(
    dag_id="tmall_warehouse",
    start_date=datetime(2026, 11, 14, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params={
        "scope": Param("sample", enum=["sample", "full"]),
        "purpose": Param("normal", enum=["normal", "recovery"]),
        "fail_after_ods": Param(False, type="boolean"),
    },
) as dag:
    tasks = []
    for stage in ('preflight','ods','model','detail_check','dws','ads','quality','publish','verify'):
        task = BashOperator(
            task_id=stage,
            bash_command='set -eu\npython /project/warehouse.py --stage "$TMALL_STAGE" --scope "$TMALL_SCOPE" --purpose "$TMALL_PURPOSE" --output "/opt/airflow/warehouse-evidence/${TMALL_SCOPE}.json" $TMALL_FAULT',
            env={
                'TMALL_STAGE': stage,
                'TMALL_SCOPE': '{{ params.scope }}',
                'TMALL_PURPOSE': '{{ params.purpose }}',
                'TMALL_RUN_KEY': '{{ run_id }}',
                'TMALL_FAULT': "{{ '--fail-after-ods' if params.fail_after_ods else '' }}",
            },
            append_env=True,
            retries=1,
            retry_delay=timedelta(seconds=10),
        )
        if tasks:
            tasks[-1] >> task
        tasks.append(task)
