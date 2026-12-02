package com.jzo2o.orders.core;

import com.alibaba.csp.sentinel.Entry;
import com.alibaba.csp.sentinel.SphU;
import com.alibaba.csp.sentinel.slots.block.BlockException;
import com.alibaba.csp.sentinel.slots.block.RuleConstant;
import com.alibaba.csp.sentinel.slots.block.flow.FlowRule;
import com.alibaba.csp.sentinel.slots.block.flow.FlowRuleManager;
import java.util.*;
import java.util.concurrent.*;
import io.micrometer.core.instrument.MeterRegistry;
import org.redisson.Redisson;
import org.redisson.api.*;
import org.redisson.config.Config;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class CouponService implements AutoCloseable {
    private final JdbcTemplate db;private final StringRedisTemplate redis;private final TransactionTemplate tx;
    private final RedissonClient locks;private final MeterRegistry metrics;
    private final boolean faultsEnabled;
    private final ThreadPoolExecutor workers=new ThreadPoolExecutor(2,4,30,TimeUnit.SECONDS,new ArrayBlockingQueue<>(32),new ThreadPoolExecutor.CallerRunsPolicy());
    private final DefaultRedisScript<Long> claim=new DefaultRedisScript<>();
    CouponService(JdbcTemplate db,StringRedisTemplate redis,TransactionTemplate tx,MeterRegistry metrics,
                  @Value("${spring.redis.host}")String host,@Value("${spring.redis.port}")int port,@Value("${spring.redis.password}")String password,
                  @Value("${app.claim-qps}")int qps,@Value("${app.faults-enabled}")boolean faultsEnabled){
        this.db=db;this.redis=redis;this.tx=tx;this.metrics=metrics;this.faultsEnabled=faultsEnabled;
        Config config=new Config();config.useSingleServer().setAddress("redis://"+host+":"+port).setPassword(password).setDatabase(8).setConnectionPoolSize(8).setConnectionMinimumIdleSize(2);
        locks=Redisson.create(config);claim.setLocation(new ClassPathResource("claim.lua"));claim.setResultType(Long.class);
        FlowRule rule=new FlowRule("coupon.claim");rule.setGrade(RuleConstant.FLOW_GRADE_QPS);rule.setCount(qps);FlowRuleManager.loadRules(Collections.singletonList(rule));
    }
    String prefix(String id){return "fulfillment:coupon:{"+id+"}:";}
    org.redisson.api.RLock submissionLock(String key){return locks.getLock(key);}
    void resetStock(String id,int stock){if(redis.opsForSet().size(prefix(id)+"users")>0)throw OrderService.reject(HttpStatus.CONFLICT,"activity already has accepted claims");redis.opsForValue().set(prefix(id)+"stock",String.valueOf(stock==0?-1:stock));}
    public Map<String,Object> create(int stock){
        if(stock<1 || stock>100000)throw new IllegalArgumentException("stock must be 1..100000");
        String id=UUID.randomUUID().toString();
        db.update("INSERT INTO f_coupon_activity(id,stock,remaining,enabled) VALUES(?,?,?,0)",id,stock,stock);
        redis.opsForValue().set(prefix(id)+"stock",String.valueOf(stock));
        db.update("UPDATE f_coupon_activity SET enabled=1 WHERE id=?",id);
        return Map.of("activityId",id,"stock",stock);
    }
    public Map<String,Object> claim(String id,long user){
        UUID.fromString(id);if(user<=0)throw new IllegalArgumentException("positive user id required");
        Entry entry=null;
        try{
            entry=SphU.entry("coupon.claim");
            return tx.execute(t->{
            // Shared locks admit concurrent claims while excluding edits/revocation.
            List<Map<String,Object>> activity=db.queryForList("SELECT * FROM f_coupon_activity WHERE id=? LOCK IN SHARE MODE",id);
            if(activity.isEmpty()||!Boolean.TRUE.equals(activity.get(0).get("enabled")))throw OrderService.reject(HttpStatus.NOT_FOUND,"activity unavailable");
            List<Map<String,Object>> times=db.queryForList("SELECT starts_at,expires_at,(starts_at<=NOW() AND expires_at>NOW()) AS in_period FROM f_activity_details WHERE activity_id=?",id);
            if(!times.isEmpty()){
                if(!ActivityService.truth(times.get(0).get("in_period")))throw OrderService.reject(HttpStatus.CONFLICT,"activity not in claim period");
            }
            Long result=redis.execute(claim,Arrays.asList(prefix(id)+"stock",prefix(id)+"users",prefix(id)+"pending"),String.valueOf(user));
            metrics.counter("coupons.claim","result",String.valueOf(result)).increment();
            if(Long.valueOf(-1).equals(result))throw OrderService.reject(HttpStatus.CONFLICT,"already claimed");
            if(Long.valueOf(-2).equals(result))throw OrderService.reject(HttpStatus.CONFLICT,"sold out");
            if(!Long.valueOf(1).equals(result))throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"coupon admission unavailable; no receipt issued");
            // Accepted is deliberately distinct from persisted. Clients verify the database-backed receipt.
            return Map.<String,Object>of("activityId",id,"userId",user,"status","ACCEPTED");
            });
        }catch(BlockException e){throw OrderService.reject(HttpStatus.TOO_MANY_REQUESTS,"coupon rate limit exceeded");}
        finally{if(entry!=null)entry.exit();}
    }
    public Map<String,Object> receipt(String id,long user){
        return Map.of("activityId",id,"userId",user,"status",db.queryForObject("SELECT COUNT(*) FROM f_coupon_claim WHERE activity_id=? AND user_id=?",Integer.class,id,user)>0?"PERSISTED":"NOT_PERSISTED");
    }
    public Map<Object,Object> failed(String id){UUID.fromString(id);return redis.opsForHash().entries(prefix(id)+"dead");}
    public void retryFailed(String id,long user){
        UUID.fromString(id);
        DefaultRedisScript<Long> script=new DefaultRedisScript<>("if redis.call('HEXISTS',KEYS[1],ARGV[1])==0 then return 0 end; redis.call('HSET',KEYS[2],ARGV[1],ARGV[1]); redis.call('HDEL',KEYS[1],ARGV[1]); redis.call('HDEL',KEYS[3],ARGV[1]); return 1",Long.class);
        Long result=redis.execute(script,Arrays.asList(prefix(id)+"dead",prefix(id)+"pending",prefix(id)+"attempts"),String.valueOf(user));
        if(!Long.valueOf(1).equals(result))throw OrderService.reject(HttpStatus.NOT_FOUND,"failed coupon entry not found");
    }
    @Scheduled(fixedDelay=1000,initialDelay=3000)
    public void synchronize(){
        // Previously accepted receipts must also drain after activity expiry/revocation.
        for(String id:db.queryForList("SELECT id FROM f_coupon_activity",String.class))workers.execute(()->flush(id));
    }
    void flush(String id){
        RLock lock=locks.getLock(prefix(id)+"sync-lock");
        try{
            if(!lock.tryLock())return;
            Set<Object> users=redis.opsForHash().keys(prefix(id)+"pending");
            int processed=0;
            for(Object user:users){
                if(++processed>100)break;
                long userId=Long.parseLong(user.toString());
                try {
                  if(faultsEnabled && db.queryForObject("SELECT COUNT(*) FROM f_coupon_faults WHERE activity_id=? AND persistence_failure=1",Integer.class,id)>0)
                      throw new IllegalStateException("injected persistence failure");
                  tx.executeWithoutResult(t->{
                    // The row lock serializes stock updates; receipt + stock decrement commit together.
                    Map<String,Object> activity=db.queryForMap("SELECT * FROM f_coupon_activity WHERE id=? FOR UPDATE",id);
                    int couponStatus=Boolean.TRUE.equals(activity.get("enabled"))&&((Number)activity.get("status")).intValue()!=4?1:4;
                    int inserted=db.update("INSERT IGNORE INTO f_coupon_claim(activity_id,user_id,status) VALUES(?,?,?)",id,userId,couponStatus);
                    if(inserted==1 && db.update("UPDATE f_coupon_activity SET remaining=CASE WHEN stock=0 THEN 0 ELSE remaining-1 END WHERE id=? AND (stock=0 OR remaining>0)",id)!=1)
                        throw new IllegalStateException("persistent stock exhausted");
                    List<Integer> days=db.queryForList("SELECT validity_days FROM f_activity_rules WHERE activity_id=?",Integer.class,id);
                    db.update("INSERT IGNORE INTO f_coupon_validity(activity_id,user_id,expires_at) VALUES(?,?,DATE_ADD(NOW(),INTERVAL ? DAY))",id,userId,days.isEmpty()?7:days.get(0));
                  });
                  redis.opsForHash().delete(prefix(id)+"pending",user.toString());
                  redis.opsForHash().delete(prefix(id)+"attempts",user.toString());
                  metrics.counter("coupons.sync","result","success").increment();
                }catch(Exception e){
                    DefaultRedisScript<Long> fail=new DefaultRedisScript<>("local n=redis.call('HINCRBY',KEYS[1],ARGV[1],1); if n>=5 then redis.call('HSET',KEYS[3],ARGV[1],ARGV[2]); redis.call('HDEL',KEYS[2],ARGV[1]); end; return n",Long.class);
                    redis.execute(fail,Arrays.asList(prefix(id)+"attempts",prefix(id)+"pending",prefix(id)+"dead"),user.toString(),e.getClass().getSimpleName());
                    metrics.counter("coupons.sync","result","failed").increment();
                }
            }
        }catch(Exception e){metrics.counter("coupons.sync","result","failed").increment();}
        finally{if(lock.isHeldByCurrentThread())lock.unlock();}
    }
    @Override public void close(){workers.shutdown();try{workers.awaitTermination(10,TimeUnit.SECONDS);}catch(InterruptedException e){Thread.currentThread().interrupt();}locks.shutdown();}
}
