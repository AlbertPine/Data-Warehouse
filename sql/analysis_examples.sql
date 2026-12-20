-- DBeaver中逐段选择执行。公开ADS支持这些分析，不运行MDX。

-- 切片：单商家单日
SELECT merchant_key,mmdd,event_count,active_users,purchase_users,purchase_user_share
FROM tmall_ads.merchant_day WHERE merchant_key=3828 AND mmdd='0511';

-- 切块：同时按商家、日期、类目与品牌缩小范围
SELECT category_key,brand_key,sum(event_count) log_rows
FROM tmall_ads.category_brand_day
WHERE merchant_key=3828 AND mmdd='0511'
GROUP BY category_key,brand_key ORDER BY log_rows DESC;

-- 上卷：同商家按月和全期汇总，去重人数在每个层级重新计算
SELECT substring(mmdd,1,2) month,grouping(month) is_total,
       uniqExact(user_key) active_users,count() log_rows
FROM tmall_ads.behavior_detail WHERE merchant_key=3828
GROUP BY ROLLUP(month) ORDER BY is_total,month;

-- 下钻：从5月进入每天
SELECT mmdd,uniqExact(user_key) active_users
FROM tmall_ads.behavior_detail WHERE merchant_key=3828 AND startsWith(mmdd,'05')
GROUP BY mmdd ORDER BY mmdd;

-- 透视：行是性别，列是月份，人数分别精确去重
SELECT gender_group,uniqExactIf(user_key,month=5) may_users,
       uniqExactIf(user_key,month=6) june_users
FROM tmall_ads.user_activity GROUP BY gender_group;

-- 明细回查：记录身份由文件和行号组成
SELECT * FROM tmall_ads.behavior_detail WHERE source_row=405194;

-- 跨事实对比：先分别汇总，再按共享商家维度对齐
SELECT a.merchant_key,a.active_users,l.labeled_pairs,l.positive_pairs,l.repeat_share
FROM tmall_ads.merchant_period a LEFT JOIN tmall_ads.repeat_sample l USING(merchant_key)
WHERE a.merchant_key=3828;

-- KPI：值、历史基准、教学目标、状态与趋势
SELECT metric,period,numerator,denominator,value,baseline,target,status,change,trend_unit,target_note
FROM tmall_ads.kpi_scorecard WHERE merchant_key=3828;
