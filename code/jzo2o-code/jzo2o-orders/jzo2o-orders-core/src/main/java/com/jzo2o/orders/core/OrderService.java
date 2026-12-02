package com.jzo2o.orders.core;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import javax.validation.constraints.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

@Service
public class OrderService {
    @org.springframework.beans.factory.annotation.Autowired private CouponTransactions couponTransactions;
    @org.springframework.beans.factory.annotation.Autowired private CourseCoupons courseCoupons;
    private final JdbcTemplate db;private final JdbcTemplate catalog; private final TransactionTemplate tx;private final OrderMapper mapper;private final OrderArchive archive;
    private final OrderSubmissionGuard submissionGuard;private final StringRedisTemplate redis; private final ObjectMapper json; private final MeterRegistry metrics;
    OrderService(JdbcTemplate db,@Qualifier("catalogJdbc")JdbcTemplate catalog,TransactionTemplate tx,StringRedisTemplate redis,ObjectMapper json,MeterRegistry metrics,OrderMapper mapper,OrderArchive archive,OrderSubmissionGuard submissionGuard) {
        this.submissionGuard=submissionGuard;this.db=db;this.catalog=catalog;this.tx=tx;this.redis=redis;this.json=json;this.metrics=metrics;this.mapper=mapper;this.archive=archive;
    }
    public static class Booking {
        @NotNull @Positive public Long userId;
        @NotNull @Positive public Long serveId;
        @NotBlank @Size(max=80) public String requestKey;
        @NotNull @Future public Instant appointmentAt;
        @Min(1) @Max(99) public int quantity=1;
        public boolean waitForPayment=false;
        public String addressJson;
        public Double lon,lat;
        public String couponActivityId;
    }
    public static ResponseStatusException reject(HttpStatus status,String reason) {return new ResponseStatusException(status,reason);}
    public static String hash(String value) {
        try { byte[] b=MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));StringBuilder s=new StringBuilder();for(byte x:b)s.append(String.format("%02x",x));return s.toString(); }
        catch(Exception e){throw new IllegalStateException(e);}
    }
    public String encode(Object value) { try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);} }
    public List<Map<String,Object>> catalog(String city) {
        if(city==null || !city.matches("[0-9]{3,12}"))throw new IllegalArgumentException("invalid city code");
        return catalog.queryForList("SELECT s.id,s.city_code,s.price,i.name FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.sale_status=2 AND i.active_status=2 AND r.active_status=2 AND s.city_code=? LIMIT 100",city);
    }
    Map<String,Object> service(long id) {
        String key="fulfillment:catalog:"+id;
        try {
            String cached=redis.opsForValue().get(key);
            if(cached!=null){metrics.counter("catalog.cache","result","hit").increment();if(cached.equals("null"))throw reject(HttpStatus.NOT_FOUND,"service unavailable");return json.readValue(cached,new TypeReference<Map<String,Object>>(){});}
        } catch(ResponseStatusException e){throw e;}catch(Exception ignored){metrics.counter("catalog.cache","result","redis_error").increment();}
        metrics.counter("catalog.cache","result","miss").increment();
        List<Map<String,Object>> rows=catalog.queryForList("SELECT s.id,s.city_code,s.price,i.name FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.id=? AND s.sale_status=2 AND i.active_status=2 AND r.active_status=2",id);
        try{redis.opsForValue().set(key,rows.isEmpty()?"null":encode(rows.get(0)),java.time.Duration.ofSeconds(rows.isEmpty()?30:60));}catch(Exception ignored){}
        if(rows.isEmpty())throw reject(HttpStatus.NOT_FOUND,"service unavailable");
        return rows.get(0);
    }
    public Map<String,Object> book(Booking b) {
        if(CourseCoupons.numeric(b.couponActivityId))return couponTransactions.execute("order-create",()->book(b,null));
        return book(b,null);
    }
    Map<String,Object> book(Booking b,String injectedFault) {
        String fingerprint=hash(b.userId+"|"+b.serveId+"|"+b.appointmentAt);
        if(b.quantity!=1||b.waitForPayment)fingerprint=hash(fingerprint+"|"+b.quantity+"|"+b.waitForPayment+"|"+b.addressJson+"|"+b.couponActivityId);
        final String requestHash=fingerprint;
        List<Map<String,Object>> old=db.queryForList("SELECT * FROM f_order_requests WHERE user_id=? AND request_key=?",b.userId,b.requestKey);
        if(!old.isEmpty())return existing(old.get(0),fingerprint);
        service(b.serveId);
        // Snapshot authoritative pricing before the write transaction. Do not nest a raw catalog
        // connection inside a ShardingSphere transaction: pool exhaustion can otherwise deadlock readers.
        Map<String,Object> price=catalog.queryForMap("SELECT s.price,s.city_code,i.name,i.id AS serve_item_id,i.img AS serve_item_img,i.unit,t.id AS serve_type_id,t.name AS serve_type_name FROM `jzo2o-foundations`.serve s JOIN `jzo2o-foundations`.serve_item i ON i.id=s.serve_item_id JOIN `jzo2o-foundations`.serve_type t ON t.id=i.serve_type_id JOIN `jzo2o-foundations`.region r ON r.id=s.region_id WHERE s.id=? AND s.sale_status=2 AND i.active_status=2 AND t.active_status=2 AND r.active_status=2",b.serveId);
        org.redisson.api.RLock submitLock=b.waitForPayment?submissionGuard.acquire(b.userId,b.serveId):null;
        boolean accepted=false;
        try {
            String id=tx.execute(status->{
                String orderId=UUID.randomUUID().toString(),eventId=UUID.randomUUID().toString();
                db.update("INSERT INTO f_order_requests(user_id,request_key,request_hash,order_id) VALUES(?,?,?,?)",b.userId,b.requestKey,requestHash,orderId);
                long cents=Math.multiplyExact(new BigDecimal(price.get("price").toString()).movePointRight(2).longValueExact(),b.quantity);
                long discount=0;
                if(b.couponActivityId!=null&&!b.couponActivityId.isBlank()){
                    if(CourseCoupons.numeric(b.couponActivityId)){
                        discount=courseCoupons.reserve(b.couponActivityId,b.userId,orderId,cents);
                    }else{
                    // Serialize a new reservation against activity revocation. The accepted order
                    // keeps its price snapshot if an activity is subsequently revoked.
                    List<Map<String,Object>> activity=db.queryForList("SELECT * FROM f_coupon_activity WHERE id=? FOR UPDATE",b.couponActivityId);
                    if(activity.isEmpty()||!Boolean.TRUE.equals(activity.get(0).get("enabled"))||((Number)activity.get(0).get("status")).intValue()==4)throw reject(HttpStatus.CONFLICT,"coupon revoked");
                    List<Integer> claimStatus=db.queryForList("SELECT status FROM f_coupon_claim WHERE activity_id=? AND user_id=? FOR UPDATE",Integer.class,b.couponActivityId,b.userId);
                    if(claimStatus.isEmpty()||claimStatus.get(0)!=1)throw reject(HttpStatus.CONFLICT,"coupon unavailable");
                    List<Map<String,Object>> offers=db.queryForList("SELECT * FROM f_activity_details WHERE activity_id=?",b.couponActivityId);
                    if(offers.isEmpty()||db.queryForObject("SELECT COUNT(*) FROM f_coupon_claim WHERE activity_id=? AND user_id=?",Integer.class,b.couponActivityId,b.userId)!=1)throw reject(HttpStatus.CONFLICT,"coupon unavailable");
                    if(db.queryForObject("SELECT COUNT(*) FROM f_coupon_validity WHERE activity_id=? AND user_id=? AND expires_at>NOW()",Integer.class,b.couponActivityId,b.userId)!=1)throw reject(HttpStatus.CONFLICT,"coupon expired");
                    Map<String,Object> offer=offers.get(0);if(cents<((Number)offer.get("threshold_cents")).longValue())throw reject(HttpStatus.CONFLICT,"coupon threshold not met");
                    db.update("INSERT IGNORE INTO f_coupon_usage(activity_id,user_id,order_id,status) VALUES(?,?,?,'AVAILABLE')",b.couponActivityId,b.userId,orderId);
                    if(db.update("UPDATE f_coupon_usage SET order_id=?,status='RESERVED' WHERE activity_id=? AND user_id=? AND status IN ('AVAILABLE','RELEASED')",orderId,b.couponActivityId,b.userId)!=1)throw reject(HttpStatus.CONFLICT,"coupon already reserved or used");
                    discount=Math.min(cents,((Number)offer.get("discount_cents")).longValue());
                    List<Map<String,Object>> rules=db.queryForList("SELECT * FROM f_activity_rules WHERE activity_id=?",b.couponActivityId);
                    if(!rules.isEmpty()&&((Number)rules.get(0).get("type")).intValue()==2)discount=cents-BigDecimal.valueOf(cents).multiply(new BigDecimal(rules.get(0).get("discount_rate").toString())).divide(BigDecimal.TEN,0,java.math.RoundingMode.HALF_UP).longValueExact();
                }
                }
                db.update("INSERT INTO f_orders(id,user_id,request_key,request_hash,serve_id,city_code,service_name,total_cents,appointment_at,status) VALUES(?,?,?,?,?,?,?,?,?,?)",orderId,b.userId,b.requestKey,requestHash,b.serveId,price.get("city_code"),price.get("name"),cents,Timestamp.from(b.appointmentAt),b.waitForPayment?"PENDING_PAYMENT":"PENDING");
                db.update("INSERT INTO f_order_details(order_id,quantity,discount_cents,payable_cents,pay_status,address_json,lon,lat,coupon_activity_id,service_json) VALUES(?,?,?,?,?,?,?,?,?,?)",orderId,b.quantity,discount,cents-discount,b.waitForPayment?"UNPAID":"NOT_REQUIRED",b.addressJson,b.lon,b.lat,b.couponActivityId,encode(price));
                if(!b.waitForPayment)db.update("INSERT INTO f_outbox(id,order_id,event_type,payload) VALUES(?,?,'ORDER_CREATED',?)",eventId,orderId,encode(Tracing.event(eventId,orderId)));
                if(injectedFault!=null)db.update("INSERT INTO f_faults(order_id,fault_type,enabled) VALUES(?,?,1)",orderId,injectedFault);
                return orderId;
            });
            metrics.counter("orders.created").increment();accepted=true;return order(id);
        }catch(DuplicateKeyException e){Map<String,Object> existing=existing(db.queryForMap("SELECT * FROM f_order_requests WHERE user_id=? AND request_key=?",b.userId,b.requestKey),fingerprint);accepted=true;return existing;}
        finally{if(!accepted&&submitLock!=null&&submitLock.isHeldByCurrentThread())submitLock.unlock();}
    }
    private Map<String,Object> existing(Map<String,Object> row,String hash){if(!hash.equals(row.get("request_hash")))throw reject(HttpStatus.CONFLICT,"request key reused with different booking");return order(row.get("order_id").toString());}
    public Map<String,Object> order(String id){Map<String,Object> row=mapper.getOrder(id);if(row==null)row=archive.find(id);if(row==null)throw reject(HttpStatus.NOT_FOUND,"order not found");return row;}
    public Map<String,Object> transition(String id,String action,long actor) {
        return tx.execute(t->{
            int count;
            switch(action){
                case "accept": count=db.update("UPDATE f_orders SET status='ASSIGNED',provider_id=?,version=version+1,updated_at=NOW(6) WHERE id=? AND status='READY' AND provider_id IS NULL",actor,id);break;
                case "start": count=db.update("UPDATE f_orders SET status='SERVING',version=version+1,updated_at=NOW(6) WHERE id=? AND status='ASSIGNED' AND provider_id=?",id,actor);break;
                case "complete": count=db.update("UPDATE f_orders SET status='COMPLETED',version=version+1,updated_at=NOW(6) WHERE id=? AND status='SERVING' AND provider_id=?",id,actor);break;
                case "cancel": count=db.update("UPDATE f_orders SET status='CANCELLED',version=version+1,updated_at=NOW(6) WHERE id=? AND status IN ('PENDING','READY') AND user_id=?",id,actor);break;
                default: throw new IllegalArgumentException("unknown order action");
            }
            if(count!=1)throw reject(HttpStatus.CONFLICT,"order state or actor does not permit action");return order(id);
        });
    }
}
