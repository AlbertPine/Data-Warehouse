INSERT INTO {db}.dws_return_7d_bucket
SELECT toUInt8({bucket}),merchant_key,anchor,count(),countIf(next_day>anchor AND next_day<=anchor+7)
FROM (
 SELECT merchant_key,days[i] anchor,days[i+1] next_day FROM (
  SELECT merchant_key,user_key,arraySort(groupArray(day_seq)) days FROM {db}.dws_merchant_user_day
  WHERE cityHash64(merchant_key,user_key)%16={bucket} GROUP BY merchant_key,user_key
 ) ARRAY JOIN arrayEnumerate(days) AS i
) WHERE anchor<={loaded_end}-7 GROUP BY merchant_key,anchor
