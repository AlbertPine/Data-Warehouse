-- @statement
CREATE TABLE {db}.ods_behavior (
 source_row UInt64, user_id String, item_id String, cat_id String,
 seller_id String, brand_id String, time_stamp String, action_type String,
 source_file LowCardinality(String) DEFAULT 'user_log_format1.csv',
 batch_id String DEFAULT '{batch}'
) ENGINE=MergeTree ORDER BY source_row
-- @statement
CREATE TABLE {db}.ods_user (
 source_row UInt64, user_id String, age_range String, gender String,
 source_file LowCardinality(String) DEFAULT 'user_info_format1.csv',
 batch_id String DEFAULT '{batch}'
) ENGINE=MergeTree ORDER BY source_row
-- @statement
CREATE TABLE {db}.ods_label (
 source_row UInt64, user_id String, merchant_id String, label String,
 source_file LowCardinality(String) DEFAULT 'train_format1.csv',
 batch_id String DEFAULT '{batch}'
) ENGINE=MergeTree ORDER BY source_row
