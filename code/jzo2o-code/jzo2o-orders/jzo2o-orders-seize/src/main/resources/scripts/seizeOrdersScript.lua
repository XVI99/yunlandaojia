-- Course atomic stock decrement + durable pending result in the same Redis script.
if redis.call('HEXISTS',KEYS[1],ARGV[1]) == 1 then return -3 end
local stock=tonumber(redis.call('HGET',KEYS[2],ARGV[1]))
if not stock or stock < 1 then return -1 end
redis.call('HINCRBY',KEYS[2],ARGV[1],-1)
redis.call('HSET',KEYS[1],ARGV[1],'['..ARGV[2]..','..ARGV[3]..','..ARGV[4]..']')
return 1
