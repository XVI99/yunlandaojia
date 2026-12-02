package com.jzo2o.orders.core;

import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

@Component
class OrderCancelStrategyManager {
    @org.springframework.beans.factory.annotation.Autowired private CouponTransactions couponTransactions;
    private final CourseCoupons courseCoupons;
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final OrderPayments payments;
    private final Map<String,OrderCancelStrategy> strategies = new HashMap<>();

    OrderCancelStrategyManager(JdbcTemplate db, TransactionTemplate tx, OrderPayments payments, CourseCoupons courseCoupons,
                               List<OrderCancelStrategy> available) {
        this.db=db; this.tx=tx; this.payments=payments;this.courseCoupons=courseCoupons;
        for(OrderCancelStrategy strategy:available) for(String key:strategy.key().split(",")) {
            if(strategies.putIfAbsent(key,strategy)!=null) throw new IllegalStateException("Duplicate cancellation strategy: "+key);
        }
    }

    void cancel(String id, CourseIdentity.Identity actor, String reason) {
        if(couponTransactions!=null){couponTransactions.execute("order-cancel",()->{cancelLocally(id,actor,reason);return null;});}
        else cancelLocally(id,actor,reason);
    }
    private void cancelLocally(String id, CourseIdentity.Identity actor, String reason) {
        BusinessService.require(reason!=null&&!reason.isBlank()&&reason.length()<=500,"cancel reason must contain 1..500 characters");
        tx.executeWithoutResult(status -> {
            // Payment confirmation takes this same lock before changing order/payment projections.
            List<Map<String,Object>> details=db.queryForList("SELECT * FROM f_order_details WHERE order_id=? FOR UPDATE",id);
            List<Map<String,Object>> orders=db.queryForList("SELECT * FROM f_orders WHERE id=? FOR UPDATE",id);
            if(details.isEmpty()||orders.isEmpty()) throw OrderService.reject(HttpStatus.NOT_FOUND,"active order not found");
            Map<String,Object> row=orders.get(0), detail=details.get(0);
            authorize(row,detail,actor);
            String state=row.get("status").toString();
            if(Set.of("CANCELLED","REFUNDING","REFUNDED","CLOSED").contains(state)) return;
            // Only actors with a strategy may trigger any cancellation side effects.
            select(actor.type,state);
            if(actor.type==0)BusinessService.require(BusinessService.instant(row.get("created_at"))
                    .isBefore(java.time.Instant.now().minusSeconds(900)),"order has not expired");
            if(actor.type!=2&&actor.type!=3) {
                payments.beforeCancel(id);
                row=db.queryForMap("SELECT * FROM f_orders WHERE id=?",id);
                detail=db.queryForMap("SELECT * FROM f_order_details WHERE order_id=?",id);
                state=row.get("status").toString();
                // A payment discovered during expiry must be committed, never cancelled as unpaid.
                if(actor.type==0&&"PAID".equals(detail.get("pay_status"))) return;
                if(Set.of("CANCELLED","CLOSED").contains(state)) {
                    audit(id,actor,reason,"PENDING_PAYMENT","CANCEL");
                    db.update("UPDATE f_coupon_usage SET status='RELEASED' WHERE order_id=? AND status='RESERVED'",id);
                    courseCoupons.release(id);
                    return;
                }
            }
            select(actor.type,state).cancel(new Context(id,actor,reason,row,detail));
        });
    }

    OrderCancelStrategy select(int type,String state) {
        OrderCancelStrategy strategy=strategies.get(type+":"+state);
        if(strategy==null) throw OrderService.reject(HttpStatus.FORBIDDEN,"current actor cannot cancel this order state");
        return strategy;
    }

    static void authorize(Map<String,Object> row,Map<String,Object> detail,CourseIdentity.Identity actor) {
        boolean allowed=actor.type==0&&actor.id==0 || actor.type==4
                || actor.type==1&&BusinessService.number(row.get("user_id"))==actor.id
                || actor.type==3&&BusinessService.number(row.get("provider_id"))==actor.id
                || actor.type==2&&(BusinessService.number(row.get("provider_id"))==actor.id
                    ||BusinessService.number(detail.get("staff_id"))==actor.id);
        if(!allowed) throw OrderService.reject(HttpStatus.FORBIDDEN,"order access denied");
    }

    void expireUnpaid() {
        for(String id:db.queryForList("SELECT id FROM f_orders WHERE status='PENDING_PAYMENT' AND created_at<DATE_SUB(NOW(),INTERVAL 15 MINUTE) LIMIT 100",String.class)) {
            try { cancel(id,new CourseIdentity.Identity(0,0,"系统定时任务"),"支付超时自动取消"); }
            catch(Exception e) { org.slf4j.LoggerFactory.getLogger(getClass()).warn("Expiry deferred for order {} ({})",id,e.getClass().getSimpleName()); }
        }
    }

    private void audit(String id,CourseIdentity.Identity actor,String reason,String previous,String action) {
        db.update("INSERT INTO f_cancellations(order_id,actor_id,actor_type,actor_name,reason,previous_status,action) VALUES(?,?,?,?,?,?,?)",
                id,actor.id,actor.type,actor.name,reason,previous,action);
    }

    class Context {
        final String id,reason; final CourseIdentity.Identity actor; final Map<String,Object> order,detail;
        Context(String id,CourseIdentity.Identity actor,String reason,Map<String,Object> order,Map<String,Object> detail) {
            this.id=id;this.actor=actor;this.reason=reason;this.order=order;this.detail=detail;
        }
        void close() {
            boolean paid="PAID".equals(detail.get("pay_status"));
            String previous=order.get("status").toString();
            courseCoupons.release(id);
            BusinessService.require(db.update("UPDATE f_orders SET status=?,version=version+1,updated_at=NOW(6) WHERE id=? AND status=?",paid?"REFUNDING":"CANCELLED",id,previous)==1,"order state changed; retry cancellation");
            audit(id,actor,reason,previous,"CANCEL");
            if(paid) {
                Map<String,Object> payment=db.queryForMap("SELECT * FROM f_payments WHERE order_id=?",id);
                db.update("INSERT IGNORE INTO f_refunds(id,order_id,payment_id,amount_cents,status,reason) VALUES(?,?,?,?,'PENDING',?)",
                        UUID.randomUUID().toString(),id,payment.get("id"),payment.get("amount_cents"),reason);
                db.update("INSERT IGNORE INTO f_refund_tasks(order_id) VALUES(?)",id);
            } else {
                db.update("UPDATE f_payments SET status='CLOSED' WHERE order_id=? AND status='PENDING'",id);
                db.update("UPDATE f_coupon_usage SET status='RELEASED' WHERE order_id=? AND status='RESERVED'",id);
            }
            db.update("UPDATE f_dispatch_offers SET status='EXPIRED' WHERE order_id=? AND status='OFFERED'",id);
        }
        void release() {
            BusinessService.require(db.update("UPDATE f_orders SET status='READY',provider_id=NULL,version=version+1,updated_at=NOW(6) WHERE id=? AND status='ASSIGNED'",id)==1,"order state changed");
            audit(id,actor,reason,"ASSIGNED","PROVIDER_RELEASE");
            db.update("UPDATE f_dispatch_offers SET status='REJECTED' WHERE order_id=? AND provider_id=?",id,order.get("provider_id"));
            db.update("UPDATE f_order_details SET provider_type=NULL,staff_id=NULL WHERE order_id=?",id);
        }
    }
}
