-- All four Hash keys share {activityId % 10}; validate before writing.
for i=1,4 do
    local t=redis.call('TYPE',KEYS[i]).ok
    if t~='none' and t~='hash' then return -3 end
end
local raw=redis.call('HGET',KEYS[1],ARGV[2])
if not raw or not string.match(raw,'^%-?%d+$') then return -3 end
local stock=tonumber(raw)
if not stock or stock < -1 or stock > 2147483647 then return -3 end
local enabled=redis.call('HGET',KEYS[4],'enabled')
local start=tonumber(redis.call('HGET',KEYS[4],'start'))
local finish=tonumber(redis.call('HGET',KEYS[4],'end'))
if not start or not finish then return -3 end
local now=tonumber(redis.call('TIME')[1])
if enabled~='1' or now<start or now>=finish then return -4 end
if redis.call('HEXISTS',KEYS[2],ARGV[1])==1 then return -1 end
if stock==0 then return -2 end
if stock>0 then redis.call('HINCRBY',KEYS[1],ARGV[2],-1) end
redis.call('HSET',KEYS[2],ARGV[1],'1')
-- Composite field prevents two activities in the same bucket overwriting the same user's claim.
redis.call('HSET',KEYS[3],ARGV[2]..':'..ARGV[1],ARGV[2])
return 1
