package com.jzo2o.market.service;

import com.alibaba.csp.sentinel.*;
import com.alibaba.csp.sentinel.slots.block.*;
import com.alibaba.csp.sentinel.slots.block.flow.*;
import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.market.handler.SeizeCouponSyncProcessHandler;
import java.util.*;
import java.util.concurrent.*;
import javax.annotation.PreDestroy;
import org.redisson.api.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.*;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
public class CouponClaimService {
    private static final org.slf4j.Logger log=org.slf4j.LoggerFactory.getLogger(CouponClaimService.class);
    private final StringRedisTemplate redis;
    private final com.jzo2o.redis.sync.SyncManager sync;
    private final java.util.concurrent.Executor workers;
    private final DefaultRedisScript<Long> script;
    public CouponClaimService(StringRedisTemplate redis,com.jzo2o.redis.sync.SyncManager sync,
                              @org.springframework.beans.factory.annotation.Qualifier("syncThreadPool")java.util.concurrent.Executor workers,
                              @Value("${market.claim-qps:200}")double qps,
                              @org.springframework.beans.factory.annotation.Qualifier("seizeCouponScript")DefaultRedisScript<Long> script){
        this.redis=redis;this.sync=sync;this.workers=workers;this.script=script;
        FlowRule rule=new FlowRule("coupon.claim");rule.setGrade(RuleConstant.FLOW_GRADE_QPS);rule.setCount(qps);
        List<FlowRule> rules=new ArrayList<>(FlowRuleManager.getRules());rules.removeIf(r->"coupon.claim".equals(r.getResource()));rules.add(rule);FlowRuleManager.loadRules(rules);
    }
    public Map<String,Object> claim(Long id,long user){
        if(id==null||id<=0||user<=0)throw new CommonException(400,"活动或用户编号无效");
        Entry entry=null;
        try{
            entry=SphU.entry("coupon.claim");
            Long result=redis.execute(script,Arrays.asList(ActivityCache.stock(id),ActivityCache.users(id),ActivityCache.pending(id),ActivityCache.meta(id)),Long.toString(user),id.toString());
            if(Long.valueOf(-1).equals(result))throw new CommonException(409,"已经领取过该活动优惠券");
            if(Long.valueOf(-2).equals(result))throw new CommonException(409,"优惠券已抢完");
            if(Long.valueOf(-4).equals(result))throw new CommonException(409,"活动未开始、已结束或已撤销");
            if(!Long.valueOf(1).equals(result))throw new CommonException(503,"活动库存尚未准备好，请稍后重试");
            return Map.of("activityId",id.toString(),"userId",user,"status","ACCEPTED");
        }catch(BlockException e){throw new CommonException(429,"领取人数较多，请稍后重试");}
        finally{if(entry!=null)entry.exit();}
    }
    /** The XXL-JOB handler dispatches the ten course Hash queues through the shared component. */
    public void synchronize(){sync.start("COUPON:SEIZE:SYNC",1,1,workers);}
}
