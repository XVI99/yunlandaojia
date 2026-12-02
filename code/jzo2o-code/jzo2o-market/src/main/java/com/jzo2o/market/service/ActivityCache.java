package com.jzo2o.market.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.jzo2o.market.mapper.ActivityMapper;
import com.jzo2o.market.model.domain.Activity;
import com.jzo2o.market.model.dto.response.SeizeCouponInfoResDTO;
import com.jzo2o.common.utils.BeanUtils;
import java.time.*;
import java.util.*;
import java.util.stream.Collectors;
import org.redisson.api.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Only the warmer reads MySQL. Consumer list requests read Redis only. */
@Service
public class ActivityCache {
    public static final String LIST="ACTIVITY:LIST", ACTIVE="COUPON:ACTIVE";
    private final ActivityMapper activities;
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final StringRedisTemplate redis;
    private final RedissonClient locks;
    private final ObjectMapper json;
    public ActivityCache(ActivityMapper activities,JdbcTemplate db,TransactionTemplate tx,
                         StringRedisTemplate redis,RedissonClient locks,ObjectMapper json){
        this.activities=activities;this.db=db;this.tx=tx;this.redis=redis;this.locks=locks;this.json=json;
    }
    public static int bucket(Object id){return Math.floorMod(Long.parseLong(id.toString()),10);}
    public static String stock(Object id){return "COUPON:RESOURCE:STOCK:{"+bucket(id)+"}";}
    public static String users(Object id){return "COUPON:SEIZE:LIST:"+id+"_{"+bucket(id)+"}";}
    public static String pending(Object id){return "QUEUE:COUPON:SEIZE:SYNC:{"+bucket(id)+"}";}
    public static String meta(Object id){return "COUPON:ACTIVITY:"+id+":{"+bucket(id)+"}";}

    public static LocalDateTime now(){return LocalDateTime.now(ZoneOffset.ofHours(8));}
    public static int status(LocalDateTime start,LocalDateTime end,int stored,LocalDateTime now){
        if(stored==4)return 4;
        if(!now.isBefore(end))return 3;
        return now.isBefore(start)?1:2;
    }
    public void preHeat(){
        RLock lock=locks.getLock("COUPON:PREHEAT:LOCK");lock.lock();
        try{
            List<SeizeCouponInfoResDTO> views=new ArrayList<>();
            for(Long id:db.queryForList("SELECT id FROM activity WHERE is_deleted=0 AND status IN(1,2) AND distribute_end_time>NOW() AND distribute_start_time<DATE_ADD(NOW(),INTERVAL 1 MONTH) ORDER BY distribute_start_time,id",Long.class)){
                SeizeCouponInfoResDTO view=tx.execute(t->{
                    Activity a=activities.lockById(id);
                    if(a==null||a.getStatus()==4||!a.getDistributeEndTime().isAfter(now())||!a.getDistributeStartTime().isBefore(now().plusMonths(1)))return null;
                    prepare(a);
                    SeizeCouponInfoResDTO v=BeanUtils.copyBean(a,SeizeCouponInfoResDTO.class);
                    if(a.getType()==2)v.setDiscountRate(a.getDiscountRate()/10);
                    return v;
                });
                if(view!=null)views.add(view);
            }
            try{redis.opsForValue().set(LIST,json.writeValueAsString(views));}
            catch(java.io.IOException e){throw new IllegalStateException("无法写入活动快照",e);}
        }finally{if(lock.isHeldByCurrentThread())lock.unlock();}
    }
    private void prepare(Activity a){
        String stock=stock(a.getId()),field=a.getId().toString();
        // Before start the warmer may refresh stock; once started HSETNX preserves admitted claims.
        if(!Boolean.TRUE.equals(redis.opsForHash().hasKey(stock,field))){
            try(org.springframework.data.redis.core.Cursor<Map.Entry<Object,Object>> cursor=redis.opsForHash().scan(pending(a.getId()),org.springframework.data.redis.core.ScanOptions.scanOptions().match(field+":*").count(100).build())){
                if(cursor.hasNext())throw new IllegalStateException("库存缺失但存在待同步领取记录，需核对后恢复");
            }
            List<String> existing=db.queryForList("SELECT CAST(user_id AS CHAR) FROM coupon WHERE activity_id=?",String.class,a.getId());
            for(String user:existing)redis.opsForHash().put(users(a.getId()),user,"1");
            redis.opsForHash().putIfAbsent(stock,field,a.getTotalNum()==0?"-1":a.getStockNum().toString());
        }else if(a.getDistributeStartTime().isAfter(now())){
            redis.opsForHash().put(stock,field,a.getTotalNum()==0?"-1":a.getStockNum().toString());
        }
        Map<String,String> metadata=new HashMap<>();
        metadata.put("enabled","1");
        metadata.put("start",Long.toString(a.getDistributeStartTime().toEpochSecond(ZoneOffset.ofHours(8))));
        metadata.put("end",Long.toString(a.getDistributeEndTime().toEpochSecond(ZoneOffset.ofHours(8))));
        redis.opsForHash().putAll(meta(a.getId()),metadata);
        redis.opsForSet().add(ACTIVE,a.getId().toString());
    }
    /** Called before revoke commits: a Redis failure aborts revocation rather than allowing stale claims. */
    public void disable(Long id){redis.opsForHash().put(meta(id),"enabled","0");}
    public List<SeizeCouponInfoResDTO> snapshot(){
        String raw=redis.opsForValue().get(LIST);
        if(raw==null)return List.of();
        try{return json.readValue(raw,new TypeReference<List<SeizeCouponInfoResDTO>>(){});}
        catch(java.io.IOException e){throw new IllegalStateException("活动缓存格式错误",e);}
    }
    public List<SeizeCouponInfoResDTO> list(int tab){
        if(tab!=1&&tab!=2)throw new com.jzo2o.common.expcetions.BadRequestException("活动标签无效");
        LocalDateTime now=now();
        int targetStatus=tab==1?2:1;
        return snapshot().stream().filter(a->status(a.getDistributeStartTime(),a.getDistributeEndTime(),a.getStatus(),now)==targetStatus)
            .filter(a->!"0".equals(redis.opsForHash().get(meta(a.getId()),"enabled")))
            .map(a->{
                a.setStatus(targetStatus);
                Object raw=redis.opsForHash().get(stock(a.getId()),a.getId().toString());
                String stock=raw==null?null:raw.toString();
                a.setRemainNum(a.getTotalNum()==0?null:(stock==null?0:Integer.parseInt(stock)));
                return a;
            }).collect(Collectors.toList());
    }
}
