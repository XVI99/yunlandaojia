package com.jzo2o.orders.core;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Original-client business contracts over the reliable order store. Payments use a separate trading service. */
@Service
public class BusinessService {
    private final JdbcTemplate db,catalog;private final OrderService orders;private final OrderArchive archive;
    private final OrderPayments payments;private final CouponService coupons;private final TransactionTemplate tx;private final ObjectMapper json;
    BusinessService(JdbcTemplate db,@Qualifier("catalogJdbc")JdbcTemplate catalog,OrderService orders,OrderArchive archive,CouponService coupons,TransactionTemplate tx,ObjectMapper json,OrderPayments payments){this.payments=payments;this.db=db;this.catalog=catalog;this.orders=orders;this.archive=archive;this.coupons=coupons;this.tx=tx;this.json=json;}
    public static void require(boolean value,String reason){if(!value)throw OrderService.reject(HttpStatus.CONFLICT,reason);}
    public static long number(Object value){return value==null?0:Long.parseLong(value.toString());}
    public static long cents(Object value){return new BigDecimal(value.toString()).movePointRight(2).longValueExact();}
    static BigDecimal money(Object value){return BigDecimal.valueOf(number(value),2);}
    public static String text(Map<String,Object> values,String key,String fallback){Object v=values.get(key);return v==null||v.toString().isBlank()?fallback:v.toString();}
    String encode(Object value){return orders.encode(value);}
    Map<String,Object> details(String id){List<Map<String,Object>> found=db.queryForList("SELECT d.*,r.status AS refund_record_status,r.refund_no,r.refund_id FROM f_order_details d LEFT JOIN f_refunds r ON r.order_id=d.order_id WHERE d.order_id=?",id);return found.isEmpty()?new HashMap<>():found.get(0);}
    Map<String,Object> own(String id,CourseIdentity.Identity actor){Map<String,Object> row=orders.order(id);boolean allowed=actor.type==4||actor.type==1&&number(row.get("user_id"))==actor.id||actor.type==3&&number(row.get("provider_id"))==actor.id||actor.type==2&&(number(row.get("provider_id"))==actor.id||number(details(id).get("staff_id"))==actor.id);if(!allowed)throw OrderService.reject(HttpStatus.FORBIDDEN,"order access denied");return row;}
    static Instant instant(Object value){if(value instanceof Timestamp)return ((Timestamp)value).toInstant();if(value instanceof Number)return Instant.ofEpochMilli(((Number)value).longValue());String t=value.toString();try{return Instant.parse(t);}catch(Exception e){return LocalDateTime.parse(t.replace(' ','T')).toInstant(ZoneOffset.UTC);}}
    static String date(Object value){return value==null?null:DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss").withZone(ZoneId.of("Asia/Shanghai")).format(instant(value));}
    public Map<String,Object> view(String id,CourseIdentity.Identity actor){
        Map<String,Object> row=own(id,actor),result=view(row);
        List<Map<String,Object>> cancellationInfo=db.queryForList("SELECT reason,actor_name,created_at FROM f_cancellations WHERE order_id=? AND action='CANCEL' ORDER BY id DESC LIMIT 1",id);
        if(!cancellationInfo.isEmpty()){Map<String,Object> info=cancellationInfo.get(0);result.put("cancelReason",info.get("reason"));result.put("cancelerName",info.get("actor_name"));result.put("cancelTime",date(info.get("created_at")));}
        List<Map<String,Object>> refundInfo=db.queryForList("SELECT completed_at FROM f_refunds WHERE order_id=?",id);
        if(!refundInfo.isEmpty())result.put("refundTime",date(refundInfo.get(0).get("completed_at")));
        if("PENDING_PAYMENT".equals(row.get("status"))){
            Timestamp now=catalog.queryForObject("SELECT UTC_TIMESTAMP()",Timestamp.class);
            long remaining=Duration.between(now.toInstant(),instant(row.get("created_at")).plusSeconds(900)).getSeconds();
            result.put("paymentRemainingSeconds",Math.max(0,Math.min(900,remaining)));
        }
        return result;
    }
    @SuppressWarnings("unchecked")
    public Map<String,Object> view(Map<String,Object> row){
        return view(row,details(row.get("id").toString()));
    }
    static int orderStatus(Map<String,Object> row,Map<String,Object> d){
        String state="REFUNDED".equals(d.get("pay_status"))?"REFUNDED":String.valueOf(row.get("status"));
        return Map.of("PENDING_PAYMENT",0,"PENDING",100,"READY",100,"ASSIGNED",200,"SERVING",300,"COMPLETED",500,"CANCELLED",600,"REFUNDING",700,"REFUNDED",700,"CLOSED",800).getOrDefault(state,100);
    }
    static int refundCode(String status){return "SUCCESS".equals(status)?2:"FAILED".equals(status)?3:1;}
    static int serveStatus(int code){return code==200?2:code==300?3:code==500?4:code==600||code==700?5:0;}
    @SuppressWarnings("unchecked")
    Map<String,Object> view(Map<String,Object> row,Map<String,Object> d){
        String id=row.get("id").toString();String state=row.get("status").toString(),pay=String.valueOf(d.get("pay_status"));
        if("REFUNDED".equals(pay))state="REFUNDED";
        int code=orderStatus(row,d);
        Map<String,Object> out=new LinkedHashMap<>();out.put("id",id);out.put("ordersId",id);out.put("ordersStatus",code);out.put("serveStatus",serveStatus(code));
        out.put("payStatus","PAID".equals(pay)?4:"REFUNDED".equals(pay)?5:2);out.put("refundStatus","REFUNDING".equals(state)?1:"REFUNDED".equals(state)?2:0);
        if(d.get("refund_record_status")!=null)out.put("refundStatus",refundCode(d.get("refund_record_status").toString()));
        out.put("refundNo",d.get("refund_no"));out.put("refundId",d.get("refund_id"));
        out.put("userId",String.valueOf(row.get("user_id")));out.put("serveProviderId",row.get("provider_id"));out.put("institutionStaffId",d.get("staff_id"));
        out.put("serveId",String.valueOf(row.get("serve_id")));out.put("serveItemName",row.get("service_name"));out.put("serveTypeName",row.get("service_name"));out.put("cityCode",row.get("city_code"));
        out.put("purNum",d.getOrDefault("quantity",1));out.put("totalAmount",money(row.get("total_cents")));out.put("discountAmount",money(d.getOrDefault("discount_cents",0)));out.put("realPayAmount",money(d.getOrDefault("payable_cents",row.get("total_cents"))));out.put("price",money(row.get("total_cents")).divide(BigDecimal.valueOf(number(d.getOrDefault("quantity",1))),2,java.math.RoundingMode.HALF_UP));
        out.put("serveStartTime",date(row.get("appointment_at")));out.put("createTime",date(row.get("created_at")));out.put("placeOrderTime",date(row.get("created_at")));out.put("payTime",date(d.get("paid_at")));out.put("serveEndTime",date(d.get("completed_at")));out.put("lon",d.get("lon"));out.put("lat",d.get("lat"));out.put("display",Boolean.TRUE.equals(d.get("hidden"))?0:1);
        try{if(d.get("address_json")!=null){Map<String,Object> a=json.readValue(d.get("address_json").toString(),Map.class);out.put("serveAddress",a.get("address"));out.put("contactsName",a.get("name"));out.put("contactsPhone",a.get("phone"));}}catch(Exception e){throw new IllegalStateException("invalid address snapshot");}
        if(d.get("service_json")!=null){
            try{
                Map<String,Object> snapshot=json.readValue(d.get("service_json").toString(),Map.class);
                out.put("serveTypeName",snapshot.get("serve_type_name"));out.put("serveTypeId",String.valueOf(snapshot.get("serve_type_id")));
                out.put("serveItemId",String.valueOf(snapshot.get("serve_item_id")));out.put("serveItemImg",snapshot.get("serve_item_img"));out.put("unit",snapshot.get("unit"));
            }catch(Exception e){throw new IllegalStateException("invalid service snapshot",e);}
        }
        return out;
    }
    public Object page(CourseIdentity.Identity actor,Map<String,String> query,boolean historical){
        int page=Math.max(1,Integer.parseInt(query.getOrDefault("pageNo","1"))),size=Math.min(100,Math.max(1,Integer.parseInt(query.getOrDefault("pageSize","10"))));
        Instant minTime=filterTime(query.get("minSortTime")),maxTime=filterTime(query.get("maxSortTime"));
        require(minTime==null||maxTime==null||!minTime.isAfter(maxTime),"invalid date range");
        List<Map<String,Object>> rows;
        if(historical){
            rows=new ArrayList<>(archive.list(actor.id,actor.type));
            String owner=actor.type==4?"1=1":actor.type==1?"user_id=?":"provider_id=?";
            Object[] params=actor.type==4?new Object[]{}:new Object[]{actor.id};
            rows.addAll(db.queryForList("SELECT * FROM f_orders WHERE ("+owner+") AND status IN ('COMPLETED','CANCELLED','REFUNDING','REFUNDED','CLOSED') ORDER BY updated_at DESC,id ASC LIMIT 2000",params));
        }else{
            String where=actor.type==4?"1=1":actor.type==1?"user_id=?":"provider_id=?";Object[] params=actor.type==4?new Object[]{}:new Object[]{actor.id};
            rows=db.queryForList("SELECT * FROM f_orders WHERE "+where+" ORDER BY updated_at DESC,id ASC LIMIT 2000",params);
        }
        if(actor.type==2){Set<String> seen=new HashSet<>();for(Map<String,Object> r:rows)seen.add(r.get("id").toString());for(String id:db.queryForList("SELECT order_id FROM f_order_details WHERE staff_id=?",String.class,actor.id))if(seen.add(id)){
            Map<String,Object> assigned=orders.order(id);
            if(!historical||Set.of("COMPLETED","CANCELLED","REFUNDING","REFUNDED","CLOSED").contains(assigned.get("status")))rows.add(assigned);
        }}
        rows.sort(Comparator.comparing((Map<String,Object> r)->instant(r.get("updated_at"))).reversed().thenComparing(r->r.get("id").toString()));
        // Batch the associated reads, then materialize DTOs for the requested page only.
        // The candidate limit remains explicit; this is not unrestricted SQL pagination.
        List<String> ids=new ArrayList<>();for(Map<String,Object> row:rows)ids.add(row.get("id").toString());
        Map<String,Map<String,Object>> detailRows=new HashMap<>();Set<String> hidden=new HashSet<>();
        for(int start=0;start<ids.size();start+=128){
            List<String> batch=ids.subList(start,Math.min(ids.size(),start+128));
            String marks=String.join(",",Collections.nCopies(batch.size(),"?"));
            for(Map<String,Object> d:db.queryForList("SELECT d.*,r.status AS refund_record_status,r.refund_no,r.refund_id FROM f_order_details d LEFT JOIN f_refunds r ON r.order_id=d.order_id WHERE d.order_id IN ("+marks+")",batch.toArray()))detailRows.put(d.get("order_id").toString(),d);
            List<Object> visibilityParams=new ArrayList<>(batch);visibilityParams.add(actor.id);visibilityParams.add(actor.type);
            hidden.addAll(db.queryForList("SELECT order_id FROM f_order_visibility WHERE order_id IN ("+marks+") AND actor_id=? AND actor_type=?",String.class,visibilityParams.toArray()));
        }
        List<Map<String,Object>> filtered=new ArrayList<>();
        for(Map<String,Object> row:rows){
            String id=row.get("id").toString();Map<String,Object> d=detailRows.getOrDefault(id,Collections.emptyMap());
            String filter=query.getOrDefault("ordersStatus",query.getOrDefault("serveStatus",""));
            Instant sortTime=instant(row.get("updated_at"));
            if(minTime!=null&&sortTime.isBefore(minTime)||maxTime!=null&&sortTime.isAfter(maxTime))continue;
            int code=orderStatus(row,d),filteredStatus=query.containsKey("ordersStatus")?code:serveStatus(code);
            if(!filter.isBlank()&&!filter.equals("-1")&&!filter.equals(String.valueOf(filteredStatus)))continue;
            if(query.containsKey("id")&&!id.contains(query.get("id")))continue;
            String refundFilter=query.getOrDefault("refundStatus","");
            int refund=d.get("refund_record_status")==null?("REFUNDED".equals(d.get("pay_status"))?2:0):refundCode(d.get("refund_record_status").toString());
            if(!refundFilter.isBlank()&&!refundFilter.equals("-1")&&!refundFilter.equals(String.valueOf(refund)))continue;
            if(hidden.contains(id)||actor.type==1&&Boolean.TRUE.equals(d.get("hidden")))continue;
            filtered.add(row);
        }
        int from=(int)Math.min(filtered.size(),((long)page-1)*size),to=Math.min(filtered.size(),from+size);
        List<Map<String,Object>> list=new ArrayList<>();
        for(Map<String,Object> row:filtered.subList(from,to)){
            Map<String,Object> dto=view(row,detailRows.getOrDefault(row.get("id").toString(),Collections.emptyMap()));
            dto.put("sortTime",date(row.get("updated_at")));list.add(dto);
        }
        return Map.of("list",list,"total",filtered.size(),"pageNo",page,"pageSize",size,"pages",(filtered.size()+size-1)/size);
    }
    static Instant filterTime(String value){
        if(value==null||value.isBlank())return null;
        try{return LocalDateTime.parse(value.replace(' ','T')).atZone(ZoneId.of("Asia/Shanghai")).toInstant();}
        catch(java.time.format.DateTimeParseException e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"date filter must use yyyy-MM-dd HH:mm:ss");}
    }
    public Map<String,Object> pay(String id,CourseIdentity.Identity actor,String requestedChannel){
        own(id,actor);return payments.pay(id,actor,requestedChannel);
    }
    public Map<String,Object> payResult(String id,CourseIdentity.Identity actor){own(id,actor);return payments.result(id);}
    public Object trading(String orderOrTrade,CourseIdentity.Identity actor){
        List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_payments WHERE id=? OR order_id=?",orderOrTrade,orderOrTrade);
        if(rows.isEmpty())throw OrderService.reject(HttpStatus.NOT_FOUND,"trade not found");Map<String,Object> p=rows.get(0);
        if(actor.type!=4&&number(p.get("user_id"))!=actor.id)throw OrderService.reject(HttpStatus.FORBIDDEN,"payment access denied");
        Map<String,Object> result=payments.result(p.get("order_id").toString());result.put("tradingAmount",money(p.get("amount_cents")));return result;
    }
    @org.springframework.beans.factory.annotation.Autowired
    private OrderCancelStrategyManager cancellation;
    public Object cancel(String id,CourseIdentity.Identity actor,String reason){
        cancellation.cancel(id,actor,reason);
        // A provider relinquishes ownership when releasing an order; return the authorized result.
        return actor.type==2||actor.type==3?view(orders.order(id)):view(id,actor);
    }
    public void refunds(){
        for(String id:db.queryForList("SELECT r.order_id FROM f_refunds r JOIN f_refund_tasks t ON t.order_id=r.order_id WHERE r.status='PENDING' AND r.next_attempt_at<=NOW() LIMIT 100",String.class)){
            try{tx.executeWithoutResult(t->{
                db.queryForList("SELECT order_id FROM f_order_details WHERE order_id=? FOR UPDATE",id);
                Map<String,Object> r=db.queryForMap("SELECT * FROM f_refunds WHERE order_id=? FOR UPDATE",id);if(!"PENDING".equals(r.get("status")))return;
                boolean fail=db.queryForObject("SELECT COUNT(*) FROM f_test_failures WHERE entity_id=? AND failure_type='REFUND' AND enabled=1",Integer.class,id)>0;
                if(fail){int tries=((Number)r.get("attempts")).intValue()+1;db.update("UPDATE f_refunds SET attempts=?,status=?,next_attempt_at=DATE_ADD(NOW(),INTERVAL ? SECOND),last_error='simulated refund failure' WHERE order_id=?",tries,tries>=5?"FAILED":"PENDING",Math.min(30,1<<tries),id);return;}
                Map<String,Object> refundResult=payments.refund(r);
                int refundStatus=((Number)refundResult.get("refundStatus")).intValue();
                if(refundStatus==1){db.update("UPDATE f_refunds SET next_attempt_at=DATE_ADD(NOW(),INTERVAL 60 SECOND),refund_no=?,refund_id=? WHERE order_id=?",refundResult.get("refundNo"),refundResult.get("refundId"),id);return;}
                BusinessService.require(refundStatus==2||refundStatus==3,"unknown refund result");
                if(refundStatus==3){db.update("UPDATE f_refunds SET status='FAILED',refund_no=?,refund_id=?,last_error='payment provider refund failed' WHERE order_id=?",refundResult.get("refundNo"),refundResult.get("refundId"),id);return;}
                db.update("UPDATE f_refunds SET status='SUCCESS',refund_no=?,refund_id=?,completed_at=NOW(6),last_error=NULL WHERE order_id=?",refundResult.get("refundNo"),refundResult.get("refundId"),id);
                db.update("DELETE FROM f_refund_tasks WHERE order_id=?",id);
                db.update("UPDATE f_order_details SET pay_status='REFUNDED' WHERE order_id=?",id);
                db.update("UPDATE f_orders SET status='REFUNDED',version=version+1,updated_at=NOW(6) WHERE id=? AND status='REFUNDING'",id);
                for(Map<String,Object> coupon:db.queryForList("SELECT activity_id,user_id FROM f_coupon_usage WHERE order_id=? AND status='USED'",id)){
                    String activity=coupon.get("activity_id").toString();Object user=coupon.get("user_id");
                    // Refund does not resurrect a revoked or expired coupon.
                    Map<String,Object> a=db.queryForMap("SELECT * FROM f_coupon_activity WHERE id=? FOR UPDATE",activity);
                    int status=((Number)a.get("status")).intValue()==4||!Boolean.TRUE.equals(a.get("enabled"))?4:db.queryForObject("SELECT COUNT(*) FROM f_coupon_validity WHERE activity_id=? AND user_id=? AND expires_at>NOW()",Integer.class,activity,user)==1?1:3;
                    db.update("UPDATE f_coupon_claim SET status=?,use_time=NULL,updated_at=NOW(6) WHERE activity_id=? AND user_id=?",status,activity,user);
                }
                db.update("UPDATE f_coupon_usage SET status='RELEASED' WHERE order_id=? AND status='USED'",id);
                courseCoupons.release(id);
            });}catch(Exception retryNextCycle){
                db.update("UPDATE f_refunds SET status=IF(attempts>=4,'FAILED','PENDING'),attempts=attempts+1,next_attempt_at=DATE_ADD(NOW(),INTERVAL 10 SECOND),last_error='refund service unavailable' WHERE order_id=? AND status='PENDING'",id);
            }
        }
    }
    public void retryRefund(String id){tx.executeWithoutResult(t->{require(db.update("UPDATE f_refunds SET status='PENDING',attempts=0,next_attempt_at=NOW() WHERE order_id=? AND status='FAILED'",id)==1,"refund is not awaiting manual retry");db.update("INSERT IGNORE INTO f_refund_tasks(order_id) VALUES(?)",id);});}
    public void expireUnpaid(){cancellation.expireUnpaid();}
    public Object hide(String id,CourseIdentity.Identity actor){Map<String,Object> row=own(id,actor);require(Set.of("CANCELLED","REFUNDED","COMPLETED").contains(row.get("status")),"only finished orders can be hidden");db.update("INSERT IGNORE INTO f_order_visibility(order_id,actor_id,actor_type) VALUES(?,?,?)",id,actor.id,actor.type);return Map.of("hidden",true);}
    public Object aggregation(String id,CourseIdentity.Identity actor){
        Map<String,Object> order=view(id,actor);Map<String,Object> result=new LinkedHashMap<>();result.put("orderInfo",order);result.put("ordersInfo",order);result.put("ordersServeInfo",order);
        List<Map<String,Object>> cancellation=db.queryForList("SELECT actor_id AS cancelUserId,actor_id AS cancellerId,actor_type AS cancelUserType,actor_type AS cancellerType,actor_name AS cancelerName,reason AS cancelReason,action,created_at AS cancelTime FROM f_cancellations WHERE order_id=? ORDER BY id DESC",id);
        List<Map<String,Object>> refunds=db.queryForList("SELECT id,status,reason,attempts,last_error,amount_cents,refund_no AS refundNo,refund_id AS refundId,created_at,completed_at FROM f_refunds WHERE order_id=?",id);
        result.put("ordersCancelInfo",cancellation.isEmpty()?Map.of():cancellation.get(0));result.put("cancellationHistory",cancellation);
        Map<String,Object> cancelInfo=cancellation.isEmpty()?new LinkedHashMap<>():cancellation.get(0);
        Map<String,Object> refundInfo=refunds.isEmpty()?new LinkedHashMap<>():refunds.get(0);
        List<Map<String,Object>> paymentRows=db.queryForList("SELECT id,channel,transaction_id FROM f_payments WHERE order_id=?",id);
        Map<String,Object> payInfo=new LinkedHashMap<>();
        payInfo.put("payStatus",number(order.get("payStatus"))>=4?4:2);
        payInfo.put("totalAmount",order.get("totalAmount"));payInfo.put("realPayAmount",order.get("realPayAmount"));payInfo.put("payTime",order.get("payTime"));
        if(!paymentRows.isEmpty()){
            Map<String,Object> payment=paymentRows.get(0);
            payInfo.put("tradingOrderNo",payment.get("id"));payInfo.put("tradingChannel",payment.get("channel"));payInfo.put("thirdOrderId",payment.get("transaction_id"));
        }
        result.put("payInfo",payInfo);
        if(!refunds.isEmpty()){
            refundInfo.put("refundStatus",refundCode(refundInfo.get("status").toString()));
            refundInfo.put("refundAmount",money(refundInfo.get("amount_cents")));refundInfo.put("realPayAmount",refundInfo.get("refundAmount"));
            for(String field:List.of("cancelerName","cancellerType","cancelTime","cancelReason"))refundInfo.put(field,cancelInfo.get(field));
            refundInfo.put("tradingChannel",payInfo.get("tradingChannel"));refundInfo.put("thirdRefundOrderId",refundInfo.get("refundId"));
            refundInfo.put("refundTime",date(refundInfo.get("completed_at")));
        }
        result.put("cancelInfo",cancelInfo);result.put("refundInfo",refundInfo);result.put("ordersRefundInfo",refundInfo);result.put("commonUserInfo",Map.of("id",order.get("userId")));return result;
    }
    @org.springframework.beans.factory.annotation.Autowired private ActivityService marketing;
    @org.springframework.beans.factory.annotation.Autowired private CourseCoupons courseCoupons;
    public Object activities(CourseIdentity.Identity actor,Map<String,String> query){return marketing.page(actor,query);}
    Object activity(String id){return marketing.detail(id);}
    public Object createActivity(Map<String,Object> input){return marketing.save(input);}
    public Object claim(String activity,CourseIdentity.Identity actor){
        if(CourseCoupons.numeric(activity))return courseCoupons.claim(activity,actor.id);
        require(db.queryForObject("SELECT COUNT(*) FROM f_activity_details WHERE activity_id=? AND starts_at<=NOW() AND expires_at>NOW()",Integer.class,activity)==1,"activity not in claim period");return coupons.claim(activity,actor.id);
    }
    public Object myCoupons(CourseIdentity.Identity actor,Long total){
        List<Map<String,Object>> list=new ArrayList<>(courseCoupons.mine(actor,total,Map.of("status","1")));
        list.addAll(marketing.mine(actor,total,Map.of("status","1")));
        return Map.of("list",list,"total",list.size());
    }
}
