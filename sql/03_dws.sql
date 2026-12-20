-- @statement
CREATE TABLE {db}.dws_merchant_user_day ENGINE=MergeTree ORDER BY (merchant_key,user_key,day_seq) AS
SELECT merchant_key,user_key,day_seq,max(action_key=2) purchased,count() event_count
FROM {db}.dwd_behavior GROUP BY merchant_key,user_key,day_seq
-- @statement
CREATE TABLE {db}.dws_category_brand_day ENGINE=MergeTree ORDER BY (merchant_key,day_seq,category_key,brand_key) AS
SELECT merchant_key,day_seq,category_key,brand_key,count() event_count,countIf(action_key=2) purchase_event_count
FROM {db}.dwd_behavior GROUP BY merchant_key,day_seq,category_key,brand_key
-- @statement
CREATE TABLE {db}.dws_user_day ENGINE=MergeTree ORDER BY (day_seq,user_key) AS
SELECT user_key,day_seq,max(purchased) purchased,sum(event_count) event_count,count() merchant_count
FROM {db}.dws_merchant_user_day GROUP BY user_key,day_seq
-- @statement
CREATE TABLE {db}.dws_merchant_repeat ENGINE=MergeTree ORDER BY merchant_key AS
SELECT merchant_key,count() labeled_pairs,sum(repeated) positive_pairs FROM {db}.dwd_repeat_label GROUP BY merchant_key
-- @statement
CREATE TABLE {db}.dws_return_7d_bucket (
 bucket UInt8,merchant_key UInt32,day_seq UInt16,eligible_users UInt64,returned_users UInt64
) ENGINE=MergeTree ORDER BY (bucket,merchant_key,day_seq)
