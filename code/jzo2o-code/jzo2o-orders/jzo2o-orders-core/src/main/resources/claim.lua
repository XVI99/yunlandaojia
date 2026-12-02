-- All keys share an activity hash tag. This script only updates Redis, never MySQL.
if redis.call('EXISTS', KEYS[1]) == 0 then return -3 end
if redis.call('SISMEMBER', KEYS[2], ARGV[1]) == 1 then return -1 end
-- -1 represents an explicitly unlimited activity; zero still means sold out.
local stock = tonumber(redis.call('GET', KEYS[1]))
if stock == nil or stock < -1 then return -3 end
if stock == 0 then return -2 end
if stock > 0 then redis.call('DECR', KEYS[1]) end
redis.call('SADD', KEYS[2], ARGV[1])
redis.call('HSET', KEYS[3], ARGV[1], ARGV[1])
return 1
