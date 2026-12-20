-- @statement
CREATE TABLE {db}.ads_merchant_day ENGINE=MergeTree ORDER BY (merchant_key,day_seq) AS
SELECT a.merchant_key,d.mmdd,a.day_seq,d.month,count() active_users,sum(purchased) purchase_users,
 purchase_users/active_users purchase_user_share,sum(event_count) event_count,'{db}' release_id
FROM {db}.dws_merchant_user_day a INNER JOIN {db}.dim_day d USING(day_seq)
GROUP BY a.merchant_key,d.mmdd,a.day_seq,d.month
-- @statement
CREATE TABLE {db}.ads_merchant_month ENGINE=MergeTree ORDER BY (merchant_key,month) AS
SELECT a.merchant_key,d.month,uniqExact(user_key) active_users,uniqExactIf(user_key,purchased=1) purchase_users,
 purchase_users/active_users purchase_user_share,sum(event_count) event_count,'{db}' release_id
FROM {db}.dws_merchant_user_day a INNER JOIN {db}.dim_day d USING(day_seq) GROUP BY a.merchant_key,d.month
-- @statement
CREATE TABLE {db}.ads_merchant_period ENGINE=MergeTree ORDER BY merchant_key AS
SELECT merchant_key,uniqExact(user_key) active_users,uniqExactIf(user_key,purchased=1) purchase_users,
 purchase_users/active_users purchase_user_share,sum(event_count) event_count,'{db}' release_id
FROM {db}.dws_merchant_user_day GROUP BY merchant_key
-- @statement
CREATE VIEW {db}.ads_repeat_sample AS SELECT merchant_key,labeled_pairs,positive_pairs,
 positive_pairs/labeled_pairs repeat_share,'{db}' release_id FROM {db}.dws_merchant_repeat
-- @statement
CREATE VIEW {db}.ads_category_brand_day AS
SELECT k.*,d.mmdd,d.month,'{db}' release_id FROM {db}.dws_category_brand_day k INNER JOIN {db}.dim_day d USING(day_seq)
-- @statement
CREATE TABLE {db}.ads_user_age_day ENGINE=MergeTree ORDER BY (mmdd,age_group,gender_group) AS
SELECT d.mmdd,u.age_group,u.gender_group,count() active_users,countIf(a.purchased=1) purchase_users,'{db}' release_id
FROM {db}.dws_user_day a INNER JOIN {db}.dim_user u USING(user_key) INNER JOIN {db}.dim_day d USING(day_seq)
GROUP BY d.mmdd,u.age_group,u.gender_group
-- @statement
CREATE VIEW {db}.ads_user_activity AS
SELECT a.user_key AS user_key,a.day_seq AS day_seq,a.purchased,a.event_count,a.merchant_count,
 d.mmdd,d.month,u.age_group,u.gender_group,'{db}' release_id
FROM {db}.dws_user_day a INNER JOIN {db}.dim_user u USING(user_key) INNER JOIN {db}.dim_day d USING(day_seq)
-- @statement
CREATE VIEW {db}.ads_merchant_return_7d AS SELECT r.*,d.mmdd,d.month,
 returned_users/nullIf(eligible_users,0) return_share,'{db}' release_id
FROM {db}.dws_merchant_return_7d r INNER JOIN {db}.dim_day d USING(day_seq)
-- @statement
CREATE VIEW {db}.ads_behavior_detail AS SELECT b.*,a.action_name,'{db}' release_id
FROM {db}.dwd_behavior b INNER JOIN {db}.dim_action a USING(action_key)
-- @statement
CREATE TABLE {db}.ads_kpi_scorecard (
 merchant_key UInt32,metric LowCardinality(String),period String,numerator UInt64,denominator Nullable(UInt64),
 value Nullable(Float64),baseline Nullable(Float64),target Nullable(Float64),status String,
 change Nullable(Float64),trend_unit String,target_note String,owner String,release_id String
) ENGINE=MergeTree ORDER BY (merchant_key,metric)
