package com.jzo2o.orders.manager.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.jzo2o.orders.base.config.OrderStateMachine;
import com.jzo2o.orders.base.enums.*;
import com.jzo2o.orders.base.model.domain.Orders;
import com.jzo2o.orders.base.model.dto.OrderSnapshotDTO;
import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.service.IOrdersManagerService;
import io.seata.spring.annotation.GlobalTransactional;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** All course order transitions go through the same state machine and transaction. */
@Service
public class OrdersLifecycleService {
    @javax.annotation.Resource private com.jzo2o.orders.base.service.IOrdersDiversionCommonService diversion;
    private final IOrdersManagerService orders;private final OrderStateMachine machine;private final JdbcTemplate db;
    private final com.jzo2o.orders.manager.strategy.OrderCancelStrategyManager cancellation;
    private final OrdersCouponService coupons;private final OrdersTradeGateway trade;
    public OrdersLifecycleService(IOrdersManagerService orders,OrderStateMachine machine,JdbcTemplate db,OrdersCouponService coupons,OrdersTradeGateway trade,com.jzo2o.orders.manager.strategy.OrderCancelStrategyManager cancellation){this.cancellation=cancellation;this.orders=orders;this.machine=machine;this.db=db;this.coupons=coupons;this.trade=trade;}
    static void require(boolean ok,String reason){if(!ok)throw new ResponseStatusException(HttpStatus.CONFLICT,reason);}
    public Orders own(long id,CourseIdentity.Identity actor){
        Orders order=orders.queryById(id);if(order==null)throw new ResponseStatusException(HttpStatus.NOT_FOUND,"订单不存在");
        boolean allowed=actor.type==0||actor.type==4||actor.type==1&&actor.id==order.getUserId();
        if(actor.type==2||actor.type==3)allowed=!db.queryForList("SELECT id FROM orders_serve WHERE orders_id=? AND serve_provider_id=?",id,actor.id).isEmpty();
        if(!allowed)throw new ResponseStatusException(HttpStatus.FORBIDDEN,"不能操作其他用户的订单");return order;
    }
    Orders lock(long id,CourseIdentity.Identity actor){db.queryForList("SELECT id FROM orders WHERE id=? FOR UPDATE",id);return own(id,actor);}
    public Object detail(long id,CourseIdentity.Identity actor){
        own(id,actor);Object dto=orders.getDetail(id);return dto;
    }
    @GlobalTransactional @Transactional public Map<String,Object> pay(long id,String channel,CourseIdentity.Identity actor){
        Orders order=lock(id,actor);require(order.getOrdersStatus()==0&&order.getPayStatus()==2,"订单已支付或已关闭");
        require(order.getCreateTime().plusMinutes(15).isAfter(LocalDateTime.now()),"订单支付已超时");
        if(!Set.of("ALI_PAY","WECHAT_PAY").contains(channel))throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"请选择有效支付渠道");
        Map<String,Object> result=trade.create(order,channel);validate(order,result);
        Long number=Long.valueOf(result.get("tradingOrderNo").toString());
        db.update("UPDATE orders SET trading_order_no=?,trading_channel=? WHERE id=? AND user_id=?",number,result.get("tradingChannel"),id,actor.id);
        OrderSnapshotDTO snapshot=BeanUtil.toBean(orders.queryById(id),OrderSnapshotDTO.class);machine.saveSnapshot(order.getUserId(),Long.toString(id),OrderStatusEnum.NO_PAY,snapshot);
        result.put("payStatus",2);return result;
    }
    void validate(Orders order,Map<String,Object> result){
        require(result!=null&&Long.parseLong(result.get("productOrderNo").toString())==order.getId(),"支付订单编号不匹配");
        require(new java.math.BigDecimal(result.get("tradingAmount").toString()).compareTo(order.getRealPayAmount())==0,"支付金额不匹配");
    }
    void applyPayResult(Orders order,Map<String,Object> result){
        validate(order,result);int state=((Number)result.get("tradingState")).intValue();
        if(state!=4||order.getPayStatus()==4)return;
        require(order.getOrdersStatus()==0,"已关闭订单不能接收付款");
        String transaction=Objects.toString(result.get("transactionId"),"");require(!transaction.isBlank(),"支付流水缺失");
        OrderSnapshotDTO snapshot=OrderSnapshotDTO.builder().userId(order.getUserId()).payTime(LocalDateTime.now()).payStatus(4)
                .tradingOrderNo(Long.valueOf(result.get("tradingOrderNo").toString())).tradingChannel((String)result.get("tradingChannel")).thirdOrderId(transaction).build();
        machine.changeStatus(order.getUserId(),order.getId().toString(),OrderStatusChangeEventEnum.PAYED,snapshot);
        diversion.diversion(orders.queryById(order.getId()));
    }
    @GlobalTransactional @Transactional public Map<String,Object> getPayResultFromTradServer(long id,CourseIdentity.Identity actor){
        Orders order=lock(id,actor);
        if(order.getPayStatus()==2&&order.getTradingOrderNo()!=null)applyPayResult(order,trade.result(order.getTradingOrderNo()));
        order=orders.queryById(id);Map<String,Object> out=new LinkedHashMap<>();out.put("id",Long.toString(id));out.put("productOrderNo",Long.toString(id));out.put("payStatus",order.getPayStatus());out.put("ordersStatus",order.getOrdersStatus());out.put("tradingOrderNo",order.getTradingOrderNo()==null?null:order.getTradingOrderNo().toString());return out;
    }
    @GlobalTransactional @Transactional public Object cancel(long id,CourseIdentity.Identity actor,String reason){
        Orders order=lock(id,actor);require(reason!=null&&!reason.isBlank()&&reason.length()<=50,"取消原因须为1至50字");
        if(order.getOrdersStatus()==600||order.getOrdersStatus()==700)return orders.getDetail(id);
        cancellation.select(actor.type,order.getOrdersStatus());
        if(actor.type==0)require(actor.id==0&&order.getOrdersStatus()==0&&order.getCreateTime().plusMinutes(15).isBefore(LocalDateTime.now()),"订单尚未达到超时取消条件");
        if(order.getPayStatus()==2&&order.getTradingOrderNo()!=null){applyPayResult(order,trade.close(order.getTradingOrderNo()));order=orders.queryById(id);}
        // Payment may have completed concurrently. Persist that result and let the next dispatch cycle handle it.
        if(actor.type==0&&order.getPayStatus()==4)return orders.getDetail(id);
        com.jzo2o.orders.manager.model.dto.OrderCancelDTO dto=com.jzo2o.orders.manager.model.dto.OrderCancelDTO.builder()
            .id(id).userId(order.getUserId()).currentUserId(actor.id).currentUserType(actor.type).currentUserName(actor.name).cancelReason(reason).build();
        cancellation.select(actor.type,order.getOrdersStatus()).cancel(dto);
        return orders.getDetail(id);
    }
    @Transactional(propagation=org.springframework.transaction.annotation.Propagation.MANDATORY)
    public void finishCancellation(com.jzo2o.orders.manager.model.dto.OrderCancelDTO dto,OrderStatusChangeEventEnum event){
        long id=dto.getId();
        CourseIdentity.Identity actor=new CourseIdentity.Identity(dto.getCurrentUserId(),dto.getCurrentUserType(),dto.getCurrentUserName());
        Orders order=orders.queryById(id);String reason=dto.getCancelReason();
        List<Long> selected=db.queryForList("SELECT coupon_id FROM orders_submission WHERE id=? AND coupon_id IS NOT NULL",Long.class,id);
        if(!selected.isEmpty())coupons.useBack(order.getUserId(),id);
        LocalDateTime now=LocalDateTime.now();OrderSnapshotDTO snapshot=OrderSnapshotDTO.builder().userId(order.getUserId()).cancellerId(actor.id).cancellerType(actor.type)
                .cancelerName(actor.name).cancelReason(reason).cancelTime(now).refundStatus(order.getPayStatus()==4?1:0).build();
        db.update("INSERT INTO orders_canceled(id,canceller_id,canceler_name,canceller_type,cancel_reason,cancel_time) VALUES(?,?,?,?,?,?)",id,actor.id,actor.name,actor.type,reason,now);
        if(order.getPayStatus()==4)db.update("INSERT INTO orders_refund(id,trading_order_no,real_pay_amount) VALUES(?,?,?)",id,order.getTradingOrderNo(),order.getRealPayAmount());
        db.update("UPDATE orders_serve SET serve_status=4 WHERE orders_id=?",id);
        db.update("DELETE FROM orders_seize WHERE id=?",id);
        db.update("DELETE FROM orders_dispatch WHERE id=?",id);
        machine.changeStatus(order.getUserId(),Long.toString(id),event,snapshot);
    }
    @GlobalTransactional @Transactional public Object hide(long id,CourseIdentity.Identity actor){
        Orders order=lock(id,actor);require(Set.of(500,600,700).contains(order.getOrdersStatus()),"只能删除已结束订单");
        db.update("UPDATE orders SET display=0 WHERE id=? AND user_id=?",id,actor.id);
        machine.saveSnapshot(order.getUserId(),Long.toString(id),OrderStatusEnum.codeOf(order.getOrdersStatus()),BeanUtil.toBean(orders.queryById(id),OrderSnapshotDTO.class));return Map.of("hidden",true);
    }
    @GlobalTransactional @Transactional public Object advance(long id,CourseIdentity.Identity actor,String action){
        Orders order=lock(id,actor);if(actor.type!=2&&actor.type!=3)throw new ResponseStatusException(HttpStatus.FORBIDDEN,"需要服务人员身份");
        OrderStatusChangeEventEnum event=action.equals("start")?OrderStatusChangeEventEnum.START_SERVE:OrderStatusChangeEventEnum.COMPLETE_SERVE;
        db.update("UPDATE orders_serve SET serve_status=?,"+(action.equals("start")?"real_serve_start_time":"real_serve_end_time")+"=NOW() WHERE orders_id=? AND serve_provider_id=?",action.equals("start")?2:3,id,actor.id);
        OrderSnapshotDTO snapshot=BeanUtil.toBean(order,OrderSnapshotDTO.class);
        if(!action.equals("start")){
            LocalDateTime end=LocalDateTime.now();snapshot.setRealServeEndTime(end);
            db.update("UPDATE orders SET real_serve_end_time=? WHERE id=? AND user_id=?",end,id,order.getUserId());
        }
        machine.changeStatus(order.getUserId(),Long.toString(id),event,snapshot);return orders.getDetail(id);
    }
    @GlobalTransactional @Transactional public void refund(long id){
        Orders order=lock(id,new CourseIdentity.Identity(0,0));
        require(order.getPayStatus()==4&&Set.of(600,700).contains(order.getOrdersStatus()),"仅已支付的取消订单可以退款");
        if(order.getRefundStatus()==2)return;
        Map<String,Object> result=trade.refund(order.getTradingOrderNo(),order.getRealPayAmount());
        require(result!=null&&result.get("refundStatus")!=null,"退款通道未返回有效结果");
        int status=Integer.parseInt(result.get("refundStatus").toString());
        require(status>=0&&status<=3,"退款状态无效");
        Long refundNo=result.get("refundNo")==null?null:Long.valueOf(result.get("refundNo").toString());
        String refundId=(String)result.get("refundId");
        db.update("UPDATE orders SET refund_status=?,refund_no=?,refund_id=? WHERE id=? AND user_id=?",status==0?1:status,refundNo,refundId,id,order.getUserId());
        OrderSnapshotDTO snapshot=cn.hutool.json.JSONUtil.toBean(machine.getCurrentSnapshot(Long.toString(id)),OrderSnapshotDTO.class);
        snapshot.setRefundStatus(status==0?1:status);snapshot.setRefundNo(refundNo);snapshot.setThirdRefundOrderId(refundId);
        if(status==2)snapshot.setRefundTime(LocalDateTime.now());
        if(status==2||status==3)db.update("DELETE FROM orders_refund WHERE id=?",id);
        machine.saveSnapshot(order.getUserId(),Long.toString(id),OrderStatusEnum.codeOf(order.getOrdersStatus()),snapshot);
    }
    public Object operationPage(CourseIdentity.Identity actor,Map<String,String> query){
        int page=Math.max(1,Integer.parseInt(query.getOrDefault("pageNo","1"))),size=Math.min(100,Math.max(1,Integer.parseInt(query.getOrDefault("pageSize","10"))));
        com.baomidou.mybatisplus.extension.plugins.pagination.Page<Orders> result=orders.lambdaQuery().orderByDesc(Orders::getCreateTime).page(new com.baomidou.mybatisplus.extension.plugins.pagination.Page<>(page,size));
        return Map.of("list",result.getRecords(),"total",result.getTotal(),"pages",result.getPages(),"pageNo",page,"pageSize",size);
    }
}
