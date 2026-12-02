package com.jzo2o.orders.core;

import java.util.*;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="app.runtime-role",havingValue="fulfillment",matchIfMissing=true)
@RestController @RequestMapping("/internal")
public class DiagnosticController {
    @org.springframework.beans.factory.annotation.Autowired private CourseCoupons courseCoupons;
    private final JdbcTemplate db;private final TransactionTemplate tx;private final OrderService orders;private final CouponService coupons;private final boolean faults;private final OrderArchive archive;
    DiagnosticController(JdbcTemplate db,TransactionTemplate tx,OrderService orders,CouponService coupons,OrderArchive archive,@Value("${app.faults-enabled}")boolean faults){this.db=db;this.tx=tx;this.orders=orders;this.coupons=coupons;this.faults=faults;this.archive=archive;}
    @PostMapping("/orders/{id}/archive") public Object archive(@PathVariable String id){return archive.archive(id);}
    @GetMapping("/orders/{id}/evidence") public Object evidence(@PathVariable String id){
        Map<String,Object> data=new LinkedHashMap<>();data.put("order",orders.order(id));
        data.put("events",db.queryForList("SELECT id,order_id,event_type,status,attempts,last_error,created_at,sent_at,TIMESTAMPDIFF(SECOND,sent_at,NOW()) AS sent_age_seconds FROM f_outbox WHERE order_id=?",id));
        data.put("consumed",db.queryForList("SELECT * FROM f_consumed WHERE order_id=?",id));
        data.put("fulfillment",db.queryForList("SELECT * FROM f_fulfillment WHERE order_id=?",id));
        data.put("payments",db.queryForList("SELECT id,status,amount_cents,paid_at FROM f_payments WHERE order_id=?",id));
        data.put("refunds",db.queryForList("SELECT id,status,attempts,last_error FROM f_refunds WHERE order_id=?",id));
        return data;
    }
    @GetMapping("/metrics") public Object metrics(){
        return Map.of("outbox",db.queryForList("SELECT status,COUNT(*) AS count,MIN(created_at) AS oldest FROM f_outbox GROUP BY status"),"orders",db.queryForList("SELECT status,COUNT(*) AS count FROM f_orders GROUP BY status"),"couponActivities",db.queryForList("SELECT id,stock,remaining,enabled FROM f_coupon_activity"));
    }
    @GetMapping("/audit/{operationId}") public Object audit(@PathVariable String operationId){return db.queryForList("SELECT * FROM f_audit WHERE operation_id=?",operationId);}
    @PostMapping("/coupons") public Object createCoupon(@RequestParam int stock){return coupons.create(stock);}
    @GetMapping("/coupons/{id}/failures") public Object couponFailures(@PathVariable String id){return CourseCoupons.numeric(id)?courseCoupons.failed(id):coupons.failed(id);}
    @PostMapping("/coupons/{id}/retry") public Object retryCoupon(@PathVariable String id,@RequestParam long userId){if(CourseCoupons.numeric(id))courseCoupons.retryFailed(id,userId);else coupons.retryFailed(id,userId);return Map.of("status","REQUEUED");}
    @PutMapping("/experiments/coupons/{id}") public Object couponFault(@PathVariable String id,@RequestParam boolean enabled){
        if(!faults)throw OrderService.reject(HttpStatus.FORBIDDEN,"fault injection disabled");
        db.update("INSERT INTO f_coupon_faults(activity_id,persistence_failure) VALUES(?,?) ON DUPLICATE KEY UPDATE persistence_failure=VALUES(persistence_failure)",id,enabled);
        return Map.of("updated",true);
    }
    @PostMapping("/experiments/orders") public Object experiment(@javax.validation.Valid @RequestBody OrderService.Booking booking,@RequestParam String fault){
        if(!faults)throw OrderService.reject(HttpStatus.FORBIDDEN,"fault injection disabled");
        if(!Set.of("PUBLISH_FAILURE","CONSUMER_FAILURE","STATE_NOT_ADVANCED").contains(fault))throw new IllegalArgumentException("unsupported fault");
        return orders.book(booking,fault);
    }
    @PutMapping("/faults/{orderId}") public Object fault(@PathVariable String orderId,@RequestBody Map<String,Object> input){
        if(!faults)throw OrderService.reject(HttpStatus.FORBIDDEN,"fault injection disabled");orders.order(orderId);
        String type=String.valueOf(input.get("type"));if(!Set.of("PUBLISH_FAILURE","CONSUMER_FAILURE","STATE_NOT_ADVANCED").contains(type))throw new IllegalArgumentException("unsupported fault");
        boolean enabled=Boolean.TRUE.equals(input.get("enabled"));
        db.update("INSERT INTO f_faults(order_id,fault_type,enabled) VALUES(?,?,?) ON DUPLICATE KEY UPDATE fault_type=VALUES(fault_type),enabled=VALUES(enabled),updated_at=NOW(6)",orderId,type,enabled);return Map.of("updated",true);
    }
    @PostMapping("/events/{eventId}/replay") public Object replay(@PathVariable String eventId,@RequestHeader("X-Operation-Id")String operation,HttpServletRequest request){
        return operate(operation,"REPLAY",eventId,request,()->{
            List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_outbox WHERE id=? FOR UPDATE",eventId);
            if(rows.isEmpty())throw OrderService.reject(HttpStatus.NOT_FOUND,"event not found");
            String order=rows.get(0).get("order_id").toString();
            if(db.queryForObject("SELECT COUNT(*) FROM f_consumed WHERE event_id=?",Integer.class,eventId)>0)throw OrderService.reject(HttpStatus.CONFLICT,"event already consumed; reconcile state instead");
            if("IN_FLIGHT".equals(rows.get(0).get("status")))throw OrderService.reject(HttpStatus.CONFLICT,"dispatcher owns event lease");
            if(db.queryForObject("SELECT COUNT(*) FROM f_faults WHERE order_id=? AND enabled=1",Integer.class,order)>0)throw OrderService.reject(HttpStatus.CONFLICT,"fault remains active");
            db.update("UPDATE f_outbox SET status='PENDING',attempts=0,next_attempt_at=NOW(6),lease_owner=NULL,lease_until=NULL WHERE id=?",eventId);
        });
    }
    @PostMapping("/orders/{id}/reconcile") public Object reconcile(@PathVariable String id,@RequestHeader("X-Operation-Id")String operation,HttpServletRequest request){
        return operate(operation,"RECONCILE",id,request,()->{
            orders.order(id);
            if(db.queryForObject("SELECT COUNT(*) FROM f_faults WHERE order_id=? AND enabled=1",Integer.class,id)>0)throw OrderService.reject(HttpStatus.CONFLICT,"fault remains active");
            if(db.queryForObject("SELECT COUNT(*) FROM f_fulfillment WHERE order_id=?",Integer.class,id)!=1
                    || db.queryForObject("SELECT COUNT(*) FROM f_consumed WHERE order_id=?",Integer.class,id)<1)
                throw OrderService.reject(HttpStatus.CONFLICT,"no committed fulfillment evidence");
            // Fulfillment receipts are immutable; check them before a single-table conditional update.
            // A joined UPDATE cannot be routed safely across sharded and single tables in this JDBC version.
            if(db.update("UPDATE f_orders SET status='READY',version=version+1,updated_at=NOW(6) WHERE id=? AND status='PENDING'",id)!=1)throw OrderService.reject(HttpStatus.CONFLICT,"reconciliation preconditions not met");
        });
    }
    private Object operate(String operation,String action,String entity,HttpServletRequest request,Runnable work){
        if(operation.length()<8||operation.length()>80)throw new IllegalArgumentException("operation id length 8..80 required");
        String hash=OrderService.hash(action+"|"+entity);
        // The admin credential authenticates the Agent; this header records its authenticated approver.
        String approver=request.getHeader("X-Approved-By");
        if(approver!=null && !approver.matches("operator(?::[a-zA-Z0-9_-]{1,30})?"))throw new IllegalArgumentException("invalid approver");
        Object actor=approver==null?request.getAttribute("actor"):approver;
        return tx.execute(t->{
            List<Map<String,Object>> previous=db.queryForList("SELECT request_hash FROM f_audit WHERE operation_id=?",operation);
            if(!previous.isEmpty()){if(!hash.equals(previous.get(0).get("request_hash")))throw OrderService.reject(HttpStatus.CONFLICT,"operation id reused");return Map.of("operationId",operation,"status","ALREADY_APPLIED");}
            db.update("INSERT INTO f_audit(operation_id,action,entity_id,request_hash,actor,details) VALUES(?,?,?,?,?,?)",operation,action,entity,hash,actor,"approved operator request");
            work.run();return Map.of("operationId",operation,"status","APPLIED");
        });
    }
}
