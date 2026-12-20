"""Seed the local course dashboard using Superset's mapped objects."""
import json
import os
import sys

from superset.app import create_app

app = create_app()
from superset.extensions import db, security_manager
from superset.models.core import Database
from superset.models.dashboard import Dashboard
from superset.models.slice import Slice
from superset.connectors.sqla.models import SqlaTable, TableColumn

with app.app_context():
    admin = security_manager.find_user(username="admin")
    if not admin:
        admin = security_manager.add_user("admin", "Course", "Admin", "admin@example.invalid",
                                          security_manager.find_role("Admin"),
                                          password=os.environ["SUPERSET_ADMIN_PASSWORD"])
    name = "天猫电商用户行为与复购数据 · 应用层"
    legacy_name = "天猫 42 已发布应用层"
    database = db.session.query(Database).filter(Database.database_name.in_((name, legacy_name))).one_or_none()
    if sys.argv[1:] == ["--rename-database-only"]:
        if database is None:
            raise RuntimeError("未找到项目原有的 Superset 数据连接")
        database.database_name = name
        db.session.commit()
        print(f"Superset database id={database.id} name={database.database_name}", flush=True)
        sys.exit(0)
    if database is None:
        database = Database(database_name=name)
        db.session.add(database)
    else:
        database.database_name = name
    secret = os.environ["CLICKHOUSE_BI_PASSWORD"]
    database.set_sqlalchemy_uri(f"clickhousedb://bi_reader:{secret}@clickhouse:8123/tmall_ads")
    db.session.commit()

    charts = [
        ("商家活跃用户与购买用户", "merchant_period", "echarts_timeseries_bar", "merchant_key",
         [("活跃用户数", "max(active_users)"), ("购买用户数", "max(purchase_users)")], ["merchant_key"]),
        ("按日查看商家活跃", "merchant_day", "echarts_timeseries_bar", "mmdd",
         [("商家日活跃人次", "sum(active_users)")], ["merchant_key","mmdd"]),
        ("类目与品牌行为分布", "category_brand_day", "echarts_timeseries_bar", "category_key",
         [("日志条数", "sum(event_count)"), ("购买日志条数", "sum(purchase_event_count)")],
         ["merchant_key","category_key","brand_key","month","mmdd"]),
        ("用户分群活跃", "user_activity", "echarts_timeseries_bar", "age_group",
         [("所选期间去重用户数", "uniqExact(user_key)")], ["month","mmdd","age_group","gender_group"]),
        ("标签样本复购比例", "repeat_sample", "big_number_total", None,
         [("复购样本比例", "sum(positive_pairs)/nullIf(sum(labeled_pairs),0)")], ["merchant_key"]),
        ("商家 7 日回访率", "merchant_return_7d", "echarts_timeseries_bar", "mmdd",
         [("回访比例", "sum(returned_users)/nullIf(sum(eligible_users),0)")], ["merchant_key","mmdd"]),
        ("商家月活跃（店内跨日去重）", "merchant_month", "echarts_timeseries_bar", "month",
         [("商家月活跃人数合计", "sum(active_users)")], ["merchant_key","month"]),
        ("运营KPI：值、目标、状态与趋势", "kpi_scorecard", "table", None,
         [], ["merchant_key"]),
    ]

    def metric(label, expression):
        return {"expressionType":"SQL","sqlExpression":expression,"label":label,
                "optionName":expression,"hasCustomLabel":True}

    def upsert_chart(spec):
        title, table, viz, axis, measures, _ = spec
        dataset = db.session.query(SqlaTable).filter_by(database_id=database.id,table_name=table,schema="tmall_ads").one_or_none()
        if dataset is None:
            dataset = SqlaTable(table_name=table,schema="tmall_ads",database=database,owners=[admin])
            db.session.add(dataset)
            db.session.flush()
        if table == 'kpi_scorecard':
            expressions=[]
            for source in ('value','baseline','target'):
                expressions.append(f"CASE WHEN {source} IS NULL THEN '—' WHEN metric='期间活跃用户数' THEN toString(toUInt64({source})) ELSE concat(toString(round({source}*100,2)), '%') END AS {source}_display")
            expressions.append("CASE WHEN change IS NULL THEN '—' WHEN trend_unit='增长率' THEN concat(toString(round(change*100,2)), '%') ELSE concat(toString(round(change,2)), '个百分点') END AS change_display")
            dataset.sql='SELECT k.*, '+', '.join(expressions)+' FROM tmall_ads.kpi_scorecard AS k'
            for c in dataset.columns:
                if c.column_name.endswith('_display'):c.expression=None
        dataset.fetch_metadata()
        labels={'merchant_key':'商家编号','mmdd':'月日','month':'月份','age_group':'年龄组',
                'gender_group':'性别','category_key':'类目编号','brand_key':'品牌编号',
                'metric':'指标','value':'实际值','baseline':'历史参考','target':'教学目标',
                'status':'状态','change':'变化','trend_unit':'变化单位','target_note':'目标说明',
                'numerator':'分子','denominator':'分母','period':'观察期间','release_id':'发布版本'}
        labels.update(value_display='实际值',baseline_display='参考值',target_display='教学目标',change_display='变化')
        for column in dataset.columns:
            if column.column_name in labels:column.verbose_name=labels[column.column_name]
        chart = db.session.query(Slice).filter_by(slice_name=title).one_or_none()
        if chart is None:
            chart = Slice(slice_name=title,owners=[admin])
            db.session.add(chart)
        chart.datasource_id, chart.datasource_type, chart.viz_type = dataset.id, "table", viz
        params = {"viz_type":viz,"datasource":f"{dataset.id}__table","row_limit":15}
        if viz == 'table':
            params.update(query_mode='raw',all_columns=['merchant_key','metric','period','value_display','baseline_display',
                          'target_display','status','change_display','numerator','denominator','target_note'],
                          row_limit=20000,adhoc_filters=[])
        elif axis:
            params.update(x_axis=axis, metrics=[metric(*m) for m in measures],
                          x_axis_sort="value", x_axis_sort_asc=False,
                          time_range="No filter", adhoc_filters=[])
        else:
            params.update(metric=metric(*measures[0]),y_axis_format=".2%",header_font_size=0.4)
        if table in ("merchant_day","merchant_return_7d","user_age_day","merchant_month"):
            params["row_limit"] = 500
            params["x_axis_sort"] = "name"
            params["x_axis_sort_asc"] = True
        if table == "merchant_return_7d":
            params["y_axis_format"] = ".1%"
        chart.params = json.dumps(params)
        db.session.commit()
        return chart, dataset

    saved = [upsert_chart(spec) for spec in charts]
    for title,slug,indices in [
        ("商家运营总览","tmall-merchants",[0,1,6,7]),
        ("类目与品牌对比","tmall-category",[2]),
        ("用户分群与样本复购","tmall-users",[3,4,5]),
    ]:
        dash = db.session.query(Dashboard).filter_by(slug=slug).one_or_none()
        if dash is None:
            dash = Dashboard(dashboard_title=title,slug=slug,published=True,owners=[admin])
            db.session.add(dash)
        dash.slices = [saved[i][0] for i in indices]
        pos = {"DASHBOARD_VERSION_KEY":"v2",
               "ROOT_ID":{"id":"ROOT_ID","type":"ROOT","children":["GRID_ID"]},
               "GRID_ID":{"id":"GRID_ID","type":"GRID","parents":["ROOT_ID"],"children":[]},
               "HEADER_ID":{"id":"HEADER_ID","type":"HEADER","meta":{"text":title}}}
        filters = []
        for i in indices:
            chart, dataset = saved[i]
            row = f"ROW-{i}"
            key = f"CHART-{chart.id}"
            pos["GRID_ID"]["children"].append(row)
            pos[row] = {"id":row,"type":"ROW","parents":["ROOT_ID","GRID_ID"],"children":[key],
                        "meta":{"background":"BACKGROUND_TRANSPARENT"}}
            pos[key] = {"id":key,"type":"CHART","parents":["ROOT_ID","GRID_ID",row],"children":[],
                        "meta":{"chartId":chart.id,"height":44,"width":12,"sliceName":chart.slice_name}}
            for col in charts[i][5]:
                default = {"extraFormData":{},"filterState":{},"ownState":{}}
                if col == 'merchant_key' and i in (1,2,5,6,7):
                    default = {'extraFormData':{'filters':[{'col':col,'op':'IN','val':[3828]}]},
                               'filterState':{'value':[3828],'label':'3828'},'ownState':{}}
                display={'merchant_key':'商家编号','mmdd':'月日','month':'月份','age_group':'年龄组','gender_group':'性别',
                         'category_key':'类目编号','brand_key':'品牌编号'}.get(col,col)
                filters.append({"id":f"NATIVE_FILTER-{i}-{col}","name":f"{chart.slice_name} · {display}",
                    "filterType":"filter_select","type":"NATIVE_FILTER","targets":[{"datasetId":dataset.id,"column":{"name":col}}],
                    "defaultDataMask":default,
                    "controlValues":{"multiSelect":i not in (6,7),"enableEmptyFilter":False,"searchAllOptions":True},
                    "cascadeParentIds":[],"scope":{"rootPath":["ROOT_ID"],
                    "excluded":[saved[j][0].id for j in indices if j!=i]}})
        dash.position_json = json.dumps(pos,ensure_ascii=False)
        dash.json_metadata = json.dumps({"native_filter_configuration":filters})
        db.session.commit()
    stale=db.session.query(Slice).filter_by(slice_name='商家月活跃（跨日去重）').one_or_none()
    if stale is not None and not stale.dashboards:
        db.session.delete(stale)
        db.session.commit()
    print("Superset: 3 dashboards, 8 charts, exact distinct users and KPI scorecard")

