package com.jzo2o.orders.core;

import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Order-side payment projection. Payment result, coupon use and Outbox commit together. */
@Service
class OrderPayments {
    @org.springframework.beans.factory.annotation.Autowired private CourseCoupons courseCoupons;
    private final JdbcTemplate db;private final TransactionTemplate tx;private final TradeClient trade;private final OrderService orders;
    OrderPayments(JdbcTemplate db,TransactionTemplate tx,TradeClient trade,OrderService orders){this.db=db;this.tx=tx;this.trade=trade;this.orders=orders;}
    Map<String,Object> payment(String id){List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_payments WHERE order_id=?",id);return rows.isEmpty()?null:rows.get(0);}
    Map<String,Object> lockDetails(String id){return db.queryForMap("SELECT * FROM f_order_details WHERE order_id=? FOR UPDATE",id);}
    static void owner(Map<String,Object> p,CourseIdentity.Identity actor){
        if(actor.type!=1||BusinessService.number(p.get("user_id"))!=actor.id)throw OrderService.reject(HttpStatus.FORBIDDEN,"payment access denied");
    }
    Map<String,Object> pay(String id,CourseIdentity.Identity actor,String channel){
        if(!Set.of("WECHAT_PAY","ALI_PAY").contains(channel))throw OrderService.reject(HttpStatus.BAD_REQUEST,"请选择微信或支付宝支付");
        tx.executeWithoutResult(t->{
            Map<String,Object> d=lockDetails(id),row=orders.order(id);
            BusinessService.require(actor.type==1&&BusinessService.number(row.get("user_id"))==actor.id,"payment owner mismatch");
            BusinessService.require("UNPAID".equals(d.get("pay_status"))&&"PENDING_PAYMENT".equals(row.get("status")),"订单已支付或已关闭，无法继续支付");
            BusinessService.require(db.queryForObject("SELECT COUNT(*) FROM f_orders WHERE id=? AND created_at>DATE_SUB(NOW(),INTERVAL 15 MINUTE)",Integer.class,id)==1,"订单支付已超时");
            Map<String,Object> p=payment(id);
            if(p==null){
                // Stable even if the local transaction rolls back after the payment service commits.
                String paymentId=UUID.nameUUIDFromBytes(("payment:"+id).getBytes(java.nio.charset.StandardCharsets.UTF_8)).toString();
                db.update("INSERT INTO f_payments(id,order_id,user_id,amount_cents,channel,status,mode) VALUES(?,?,?,?,?,'PENDING','COURSE')",paymentId,id,actor.id,d.get("payable_cents"),channel);p=payment(id);
            }
            BusinessService.require("PENDING".equals(p.get("status")),"交易已关闭");
            BusinessService.require("COURSE".equals(p.get("mode")),"历史模拟交易不能转成真实付款，请取消后重新下单");
            db.update("INSERT IGNORE INTO f_trade_bindings(payment_id) VALUES(?)",p.get("id"));
        });
        // The intent is durable before the remote create call. Cancellation and reconciliation
        // can still find it when the response is lost or this transaction fails.
        return tx.execute(t->{
            lockDetails(id);Map<String,Object> p=payment(id);
            BusinessService.require("PENDING_PAYMENT".equals(orders.order(id).get("status"))&&"PENDING".equals(p.get("status")),"订单已支付或已关闭");
            Map<String,Object> result=trade.create(p,channel);validate(p,result);
            db.update("UPDATE f_payments SET channel=?,mode=? WHERE id=?",result.get("tradingChannel"),result.get("mode"),p.get("id"));
            Map<String,Object> out=new LinkedHashMap<>(result);out.put("payStatus",2);return out;
        });
    }
    static void validate(Map<String,Object> payment,Map<String,Object> result){
        BusinessService.require(result!=null&&payment.get("id").equals(result.get("tradingOrderNo"))&&payment.get("order_id").equals(result.get("productOrderNo")),"payment identity mismatch");
        BusinessService.require(BusinessService.cents(result.get("tradingAmount"))==BusinessService.number(payment.get("amount_cents")),"payment amount mismatch");
    }
    void apply(String id,Map<String,Object> result){
        Map<String,Object> d=lockDetails(id),p=payment(id);validate(p,result);
        db.update("UPDATE f_payments SET mode=?,channel=? WHERE id=?",result.get("mode"),result.get("tradingChannel"),p.get("id"));
        int state=((Number)result.get("tradingState")).intValue();
        if(state==2||"PAID".equals(p.get("status")))return;
        if(state==4){
            String transaction=Objects.toString(result.get("transactionId"),"");BusinessService.require(!transaction.isBlank(),"payment transaction identifier missing");
            BusinessService.require("PENDING".equals(p.get("status"))&&"UNPAID".equals(d.get("pay_status"))&&"PENDING_PAYMENT".equals(orders.order(id).get("status")),"closed order cannot accept payment");
            db.update("UPDATE f_payments SET status='PAID',callback_id=?,transaction_id=?,paid_at=NOW(6) WHERE id=?",transaction,transaction,p.get("id"));
            db.update("UPDATE f_order_details SET pay_status='PAID',paid_at=NOW(6) WHERE order_id=?",id);
            for(Map<String,Object> coupon:db.queryForList("SELECT activity_id,user_id FROM f_coupon_usage WHERE order_id=? AND status='RESERVED'",id))
                db.update("UPDATE f_coupon_claim SET status=2,use_time=NOW(6),updated_at=NOW(6) WHERE activity_id=? AND user_id=?",coupon.get("activity_id"),coupon.get("user_id"));
            db.update("UPDATE f_coupon_usage SET status='USED' WHERE order_id=? AND status='RESERVED'",id);
            courseCoupons.use(id);
            BusinessService.require(db.update("UPDATE f_orders SET status='PENDING',version=version+1,updated_at=NOW(6) WHERE id=? AND status='PENDING_PAYMENT'",id)==1,"order payment state conflict");
            String event=UUID.randomUUID().toString();db.update("INSERT INTO f_outbox(id,order_id,event_type,payload) VALUES(?,?,'ORDER_CREATED',?)",event,id,orders.encode(Tracing.event(event,id)));
        }else if(state==3||state==5){
            String terminal=state==3?"FAILED":"CLOSED";
            db.update("UPDATE f_payments SET status=? WHERE id=? AND status='PENDING'",terminal,p.get("id"));
            db.update("UPDATE f_orders SET status=?,version=version+1,updated_at=NOW(6) WHERE id=? AND status='PENDING_PAYMENT'",state==3?"CLOSED":"CANCELLED",id);
            db.update("UPDATE f_coupon_usage SET status='RELEASED' WHERE order_id=? AND status='RESERVED'",id);
            courseCoupons.release(id);
        }else throw OrderService.reject(HttpStatus.BAD_GATEWAY,"unknown payment state");
    }
    Map<String,Object> result(String id){
        return tx.execute(t->{lockDetails(id);Map<String,Object> p=payment(id);
            if(p!=null&&"PENDING".equals(p.get("status"))&&"COURSE".equals(p.get("mode"))){
                try{apply(id,trade.query(p.get("id").toString()));}
                catch(org.springframework.web.server.ResponseStatusException e){if(e.getStatus()!=HttpStatus.NOT_FOUND)throw e;}
            }
            p=payment(id);Map<String,Object> out=new LinkedHashMap<>();out.put("productOrderNo",id);out.put("id",id);
            out.put("payStatus",p!=null&&"PAID".equals(p.get("status"))?4:2);out.put("ordersStatus",orders.order(id).get("status"));
            if(p!=null){out.put("tradingOrderNo",p.get("id"));out.put("tradingChannel",p.get("channel"));out.put("tradingState",state(p));out.put("transactionId",p.get("transaction_id"));}return out;});
    }
    static int state(Map<String,Object> p){return "PAID".equals(p.get("status"))?4:"FAILED".equals(p.get("status"))?3:"CLOSED".equals(p.get("status"))?5:2;}
    void beforeCancel(String id){
        Map<String,Object> p=payment(id);if(p==null||!"PENDING".equals(p.get("status")))return;
        if(!"COURSE".equals(p.get("mode")))return;
        try{apply(id,trade.close(p.get("id").toString()));}
        catch(org.springframework.web.server.ResponseStatusException e){if(e.getStatus()!=HttpStatus.NOT_FOUND)throw e;}
    }
    @Scheduled(fixedDelay=10000,initialDelay=10000)
    public void reconcile(){
        for(String id:db.queryForList("SELECT order_id FROM f_payments WHERE status='PENDING' AND mode='COURSE' ORDER BY created_at LIMIT 20",String.class))
            try{result(id);}catch(Exception retryNextCycle){/* Keep the pending projection for retry. */}
    }
    Map<String,Object> refund(Map<String,Object> refund){
        Map<String,Object> p=payment(refund.get("order_id").toString());
        BusinessService.require(p!=null&&"COURSE".equals(p.get("mode")),"历史模拟付款没有可退款的真实交易");
        return trade.refund(refund);
    }
}
