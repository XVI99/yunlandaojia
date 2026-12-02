package com.jzo2o.orders.core;

import com.alibaba.csp.sentinel.Entry;
import com.alibaba.csp.sentinel.SphU;
import com.alibaba.csp.sentinel.slots.block.BlockException;
import io.micrometer.core.instrument.MeterRegistry;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.Timestamp;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.concurrent.*;
import javax.annotation.PreDestroy;
import org.redisson.api.RLock;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.*;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Orders use the marketing service through Feign and Seata when remote coupons are enabled.
 * Updatable views remain for reads and compatibility with reservations created before that switch.
 */
@Service
public class CourseCoupons {
    @org.springframework.beans.factory.annotation.Autowired private MarketingCouponClient marketingClient;
    static final String NOW="DATE_ADD(UTC_TIMESTAMP(),INTERVAL 8 HOUR)";
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final StringRedisTemplate redis;
    private final CouponService legacy;
    private final MeterRegistry metrics;

    CourseCoupons(JdbcTemplate db,TransactionTemplate tx,StringRedisTemplate redis,
                  CouponService legacy,MeterRegistry metrics){
        this.db=db;this.tx=tx;this.redis=redis;this.legacy=legacy;this.metrics=metrics;
    }
    static boolean numeric(String id){return id!=null&&id.matches("[1-9][0-9]{0,18}");}
    static long identifier(String id){
        try {long n=Long.parseLong(id);if(n>0)return n;}catch(Exception ignored){}
        throw OrderService.reject(HttpStatus.BAD_REQUEST,"无效的优惠券编号");
    }
    static String prefix(String id){return "course:coupon:{"+id+"}:";}
    private static long nextId(){return UUID.randomUUID().getMostSignificantBits()&Long.MAX_VALUE;}
    static String date(Object value){
        if(value==null)return null;
        DateTimeFormatter format=DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
        if(value instanceof java.time.LocalDateTime)return format.format((java.time.LocalDateTime)value);
        return format.withZone(ZoneOffset.UTC).format(((Timestamp)value).toInstant());
    }
    private static long cents(Object value){return value==null?0:BusinessService.cents(value);}
    private static void require(boolean good,String message){BusinessService.require(good,message);}
    private Map<String,Object> activity(long id,boolean write){
        List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_market_activity WHERE id=? AND is_deleted=0 "+(write?"FOR UPDATE":"LOCK IN SHARE MODE"),id);
        if(rows.isEmpty())throw OrderService.reject(HttpStatus.NOT_FOUND,"优惠券活动不存在");
        return rows.get(0);
    }

    // Compatibility port delegates to the canonical marketing service with the caller's signed token.
    @org.springframework.beans.factory.annotation.Value("${app.market-url:http://127.0.0.1:11510}")
    private String marketUrl;
    @SuppressWarnings("unchecked")
    private Object forward(org.springframework.http.HttpMethod method,String path,Object body){
        org.springframework.web.context.request.ServletRequestAttributes attributes=
            (org.springframework.web.context.request.ServletRequestAttributes)org.springframework.web.context.request.RequestContextHolder.getRequestAttributes();
        if(attributes==null)throw OrderService.reject(HttpStatus.FORBIDDEN,"authenticated request required");
        org.springframework.http.HttpHeaders headers=new org.springframework.http.HttpHeaders();
        headers.set("Authorization",attributes.getRequest().getHeader("Authorization"));
        headers.setContentType(org.springframework.http.MediaType.APPLICATION_JSON);
        org.springframework.http.client.SimpleClientHttpRequestFactory factory=new org.springframework.http.client.SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(2000);factory.setReadTimeout(8000);
        try{
            Map<String,Object> response=new org.springframework.web.client.RestTemplate(factory)
                .exchange(marketUrl+path,method,new org.springframework.http.HttpEntity<>(body,headers),Map.class).getBody();
            if(response==null||!Integer.valueOf(200).equals(response.get("code")))
                throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"marketing request failed");
            return response.get("data");
        }catch(org.springframework.web.client.HttpStatusCodeException e){
            throw OrderService.reject(e.getStatusCode(),"marketing request rejected");
        }catch(org.springframework.web.client.ResourceAccessException e){
            throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"marketing service unavailable");
        }
    }
    @SuppressWarnings("unchecked")
    public List<Map<String,Object>> activities(Map<String,String> query){
        int tab=ActivityService.integer(query.get("tabType"),1);
        ActivityService.valid(tab==1||tab==2,"invalid activity tab");
        return (List<Map<String,Object>>)forward(org.springframework.http.HttpMethod.GET,"/market/consumer/activity/list?tabType="+tab,null);
    }
    public Object claim(String id,long user){
        return forward(org.springframework.http.HttpMethod.POST,"/market/consumer/coupon/seize",Map.of("id",identifier(id)));
    }
    public Map<Object,Object> failed(String id){identifier(id);return redis.opsForHash().entries(prefix(id)+"dead");}
    public void retryFailed(String id,long user){
        identifier(id);ActivityService.valid(user>0,"用户编号无效");
        DefaultRedisScript<Long> retry=new DefaultRedisScript<>(
                "if redis.call('HEXISTS',KEYS[1],ARGV[1])==0 then return 0 end; redis.call('HSET',KEYS[2],ARGV[1],ARGV[1]); redis.call('HDEL',KEYS[1],ARGV[1]); redis.call('HDEL',KEYS[3],ARGV[1]); return 1",Long.class);
        if(!Long.valueOf(1).equals(redis.execute(retry,Arrays.asList(prefix(id)+"dead",prefix(id)+"pending",prefix(id)+"attempts"),String.valueOf(user))))
            throw OrderService.reject(HttpStatus.NOT_FOUND,"未找到待重试的领取记录");
    }
    public List<Map<String,Object>> mine(CourseIdentity.Identity actor,Long total,Map<String,String> query){
        if(marketingClient.enabled&&total!=null)return marketingClient.available(actor.id,total);
        int status=ActivityService.integer(query.get("status"),1);ActivityService.valid(status>=1&&status<=4,"优惠券状态无效");
        String last=ActivityService.value(query,"lastId");
        if(!last.isEmpty()&&!numeric(last))return List.of();
        String effective="CASE WHEN r.status='USED' OR c.status=2 THEN 2 WHEN a.status=4 OR c.status=4 THEN 4 WHEN c.validity_time<="+NOW+" THEN 3 ELSE c.status END";
        List<Object> args=new ArrayList<>();args.add(actor.id);args.add(status);
        String where=" WHERE c.user_id=? AND c.is_deleted=0 AND ("+effective+")=?";
        if(status==1)where+=" AND (r.status IS NULL OR r.status='RELEASED')";
        if(!last.isEmpty()){where+=" AND c.id<?";args.add(identifier(last));}
        List<Map<String,Object>> result=new ArrayList<>();
        for(Map<String,Object> c:db.queryForList("SELECT c.*,"+effective+" AS effective_status FROM f_market_coupon c JOIN f_market_activity a ON a.id=c.activity_id LEFT JOIN f_market_reservation r ON r.coupon_id=c.id"+where+" ORDER BY c.id DESC",args.toArray())){
            if(total!=null&&total<cents(c.get("amount_condition")))continue;
            Map<String,Object> v=new LinkedHashMap<>();v.put("id",c.get("id").toString());v.put("activityId",c.get("activity_id").toString());v.put("name",c.get("name"));
            long discount=total==null?cents(c.get("discount_amount")):discount(c,total);
            v.put("discountAmount",BigDecimal.valueOf(discount,2));v.put("amountCondition",c.get("amount_condition"));
            v.put("validityTime",date(c.get("validity_time")));v.put("status",c.get("effective_status"));v.put("type",c.get("type"));
            v.put("discountRate",new BigDecimal(c.get("discount_rate").toString()).divide(BigDecimal.TEN));
            result.add(v);if(total==null&&result.size()==10)break;
        }
        return result;
    }
    static long discount(Map<String,Object> coupon,long total){
        if(BusinessService.number(coupon.get("type"))==1)return Math.min(total,cents(coupon.get("discount_amount")));
        long payable=BigDecimal.valueOf(total).multiply(new BigDecimal(coupon.get("discount_rate").toString()))
                .divide(BigDecimal.valueOf(100),0,RoundingMode.HALF_UP).longValueExact();
        return Math.max(0,Math.min(total,total-payable));
    }

    // Called inside the order transaction; the remote path writes off at placement.
    long reserve(String couponId,long user,String order,long total){
        long id=identifier(couponId);
        if(marketingClient.enabled)return marketingClient.use(id,user,order,total);
        List<Long> activities=db.queryForList("SELECT activity_id FROM f_market_coupon WHERE id=? AND user_id=? AND is_deleted=0",Long.class,id,user);
        require(!activities.isEmpty(),"优惠券不属于当前用户");
        Map<String,Object> a=activity(activities.get(0),true);
        Map<String,Object> c=db.queryForMap("SELECT * FROM f_market_coupon WHERE id=? FOR UPDATE",id);
        require(BusinessService.number(a.get("status"))!=4&&BusinessService.number(c.get("status"))==1,"优惠券已使用或已作废");
        require(db.queryForObject("SELECT COUNT(*) FROM f_market_coupon WHERE id=? AND validity_time>"+NOW,Integer.class,id)==1,"优惠券已过期");
        require(total>=cents(c.get("amount_condition")),"订单金额未达到优惠券门槛");
        long amount=discount(c,total);
        List<Map<String,Object>> old=db.queryForList("SELECT * FROM f_market_reservation WHERE coupon_id=? FOR UPDATE",id);
        if(old.isEmpty())
            db.update("INSERT INTO f_market_reservation(coupon_id,activity_id,user_id,order_id,status,discount_cents,created_at,updated_at) VALUES(?,?,?,?,'RESERVED',?,"+NOW+","+NOW+")",id,a.get("id"),user,order,amount);
        else{
            require("RELEASED".equals(old.get(0).get("status")),"优惠券已被其他订单占用或使用");
            require(db.update("UPDATE f_market_reservation SET order_id=?,status='RESERVED',discount_cents=?,updated_at="+NOW+" WHERE coupon_id=? AND status='RELEASED'",order,amount,id)==1,"优惠券状态已变化");
        }
        return amount;
    }

    private Map<String,Object> reservation(String order){
        List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_market_reservation WHERE order_id=?",order);
        if(rows.isEmpty())return null;
        Map<String,Object> row=rows.get(0);activity(BusinessService.number(row.get("activity_id")),true);
        db.queryForMap("SELECT id FROM f_market_coupon WHERE id=? FOR UPDATE",row.get("coupon_id"));
        return db.queryForMap("SELECT * FROM f_market_reservation WHERE order_id=? FOR UPDATE",order);
    }
    void use(String order){
        Map<String,Object> r=reservation(order);if(r==null||"USED".equals(r.get("status")))return;
        require("RESERVED".equals(r.get("status")),"优惠券占用状态异常");
        // Accepted order pricing remains valid after subsequent expiry/revocation.
        db.update("UPDATE f_market_coupon SET status=2,use_time="+NOW+",orders_id=?,update_time="+NOW+" WHERE id=?",order,r.get("coupon_id"));
        db.update("INSERT INTO f_market_write_off(id,coupon_id,user_id,orders_id,activity_id,write_off_time) VALUES(?,?,?,?,?,"+NOW+")",nextId(),r.get("coupon_id"),r.get("user_id"),order,r.get("activity_id"));
        db.update("UPDATE f_market_reservation SET status='USED',updated_at="+NOW+" WHERE coupon_id=?",r.get("coupon_id"));
    }
    void release(String order){
        if(marketingClient.enabled){
            List<Map<String,Object>> details=db.queryForList("SELECT coupon_activity_id FROM f_order_details WHERE order_id=?",order);
            if(!details.isEmpty())details.get(0).put("user_id",db.queryForObject("SELECT user_id FROM f_orders WHERE id=?",Long.class,order));
            if(!details.isEmpty()&&numeric(String.valueOf(details.get(0).get("coupon_activity_id")))
                    &&db.queryForObject("SELECT COUNT(*) FROM f_market_write_off WHERE orders_id=?",Integer.class,order)>0){
                marketingClient.useBack(BusinessService.number(details.get(0).get("user_id")),order);return;
            }
        }
        Map<String,Object> r=reservation(order);if(r==null||"RELEASED".equals(r.get("status")))return;
        if("USED".equals(r.get("status"))){
            db.update("INSERT INTO f_market_use_back(id,coupon_id,user_id,use_back_time,write_off_time) SELECT ?,id,user_id,"+NOW+",use_time FROM f_market_coupon WHERE id=?",nextId(),r.get("coupon_id"));
            db.update("DELETE FROM f_market_write_off WHERE coupon_id=? AND orders_id=?",r.get("coupon_id"),order);
        }
        int status=db.queryForObject("SELECT CASE WHEN a.status=4 THEN 4 WHEN c.validity_time<="+NOW+" THEN 3 ELSE 1 END FROM f_market_coupon c JOIN f_market_activity a ON a.id=c.activity_id WHERE c.id=?",Integer.class,r.get("coupon_id"));
        db.update("UPDATE f_market_coupon SET status=?,use_time=NULL,orders_id=NULL,update_time="+NOW+" WHERE id=?",status,r.get("coupon_id"));
        db.update("UPDATE f_market_reservation SET status='RELEASED',updated_at="+NOW+" WHERE coupon_id=?",r.get("coupon_id"));
    }
}
