-- @statement
CREATE TABLE {db}.dim_user ENGINE=MergeTree ORDER BY user_key AS
SELECT toUInt32OrZero(user_id) user_key,
 toUInt8OrZero(age_range) age_code,
 if(age_range IN ('','0'),'未知',concat('年龄组',age_range)) age_group,
 toUInt8OrDefault(gender,2) gender_code,
 multiIf(gender='0','女性',gender='1','男性','未知') gender_group,
 source_row FROM {db}.ods_user
-- @statement
CREATE TABLE {db}.dim_merchant ENGINE=MergeTree ORDER BY merchant_key AS
SELECT merchant_key,max(has_behavior) has_behavior,max(has_label) has_label FROM (
 SELECT toUInt32OrZero(seller_id) merchant_key,toUInt8(1) has_behavior,toUInt8(0) has_label FROM {db}.ods_behavior GROUP BY seller_id
 UNION ALL SELECT toUInt32OrZero(merchant_id),toUInt8(0),toUInt8(1) FROM {db}.ods_label GROUP BY merchant_id
) GROUP BY merchant_key
-- @statement
CREATE TABLE {db}.dim_day ENGINE=MergeTree ORDER BY day_seq AS
SELECT toUInt16(number+1) day_seq,
 formatDateTime(addDays(toDate('2000-05-11'),number),'%m%d') mmdd,
 toUInt8(toMonth(addDays(toDate('2000-05-11'),number))) month,
 toUInt8(toDayOfMonth(addDays(toDate('2000-05-11'),number))) day,
 formatDateTime(addDays(toDate('2000-05-11'),number),'%m') month_label,
 toUInt16(184-number) days_to_peak,toUInt8(number=184) is_peak,
 toUInt8(number+1<={loaded_end}) in_loaded_range,
 toUInt8(number+8<={loaded_end}) return_window_complete,
 if(number<9,'无点击观测，谨慎比较','历史样本观察期') coverage_note
FROM numbers(185)
-- @statement
CREATE TABLE {db}.dim_action ENGINE=MergeTree ORDER BY action_key AS
SELECT toUInt8(tupleElement(a,1)) action_key,tupleElement(a,2) action_name
FROM (SELECT arrayJoin([(0,'点击'),(1,'加购'),(2,'购买'),(3,'收藏')]) a)
-- @statement
CREATE TABLE {db}.dwd_behavior_quarantine ENGINE=MergeTree ORDER BY source_row AS
SELECT o.*,multiIf(d.day_seq=0,'日期超出0511至1111',o.action_type NOT IN ('0','1','2','3'),'无效动作码','无效业务编号') reason
FROM {db}.ods_behavior o LEFT JOIN {db}.dim_day d ON o.time_stamp=d.mmdd
WHERE d.day_seq=0 OR o.action_type NOT IN ('0','1','2','3')
 OR least(toUInt32OrZero(o.user_id),toUInt32OrZero(o.seller_id),toUInt32OrZero(o.item_id),toUInt32OrZero(o.cat_id))=0
 OR (o.brand_id!='' AND toUInt32OrZero(o.brand_id)=0)
-- @statement
CREATE TABLE {db}.dwd_behavior (
 source_row UInt64, merchant_key UInt32,user_key UInt32,item_key UInt32,
 category_key UInt32,brand_key UInt32,mmdd FixedString(4),day_seq UInt16,action_key UInt8,
 source_file LowCardinality(String) DEFAULT 'user_log_format1.csv',batch_id String DEFAULT '{batch}'
) ENGINE=MergeTree PARTITION BY substring(mmdd,1,2)
ORDER BY (merchant_key,day_seq,user_key,source_row)
-- @statement
INSERT INTO {db}.dwd_behavior (source_row,merchant_key,user_key,item_key,category_key,brand_key,mmdd,day_seq,action_key)
SELECT o.source_row,toUInt32OrZero(o.seller_id),toUInt32OrZero(o.user_id),toUInt32OrZero(o.item_id),
 toUInt32OrZero(o.cat_id),toUInt32OrZero(o.brand_id),o.time_stamp,d.day_seq,toUInt8(o.action_type)
FROM {db}.ods_behavior o INNER JOIN {db}.dim_day d ON o.time_stamp=d.mmdd
WHERE o.action_type IN ('0','1','2','3')
 AND least(toUInt32OrZero(o.user_id),toUInt32OrZero(o.seller_id),toUInt32OrZero(o.item_id),toUInt32OrZero(o.cat_id))>0
 AND (o.brand_id='' OR toUInt32OrZero(o.brand_id)>0)
-- @statement
CREATE TABLE {db}.dwd_repeat_label ENGINE=MergeTree ORDER BY (merchant_key,user_key) AS
SELECT source_row,toUInt32OrZero(user_id) user_key,toUInt32OrZero(merchant_id) merchant_key,
 toUInt8(label) repeated,source_file,batch_id FROM {db}.ods_label
WHERE label IN ('0','1') AND least(toUInt32OrZero(user_id),toUInt32OrZero(merchant_id))>0
-- @statement
CREATE TABLE {db}.dim_item ENGINE=MergeTree ORDER BY item_key AS SELECT item_key FROM {db}.dwd_behavior GROUP BY item_key
-- @statement
CREATE TABLE {db}.dim_category ENGINE=MergeTree ORDER BY category_key AS SELECT category_key FROM {db}.dwd_behavior GROUP BY category_key
-- @statement
CREATE TABLE {db}.dim_brand ENGINE=MergeTree ORDER BY brand_key AS SELECT brand_key FROM {db}.dwd_behavior GROUP BY brand_key
