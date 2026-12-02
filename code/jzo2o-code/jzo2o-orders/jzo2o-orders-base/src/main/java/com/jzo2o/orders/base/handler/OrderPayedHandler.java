package com.jzo2o.orders.base.handler;

import com.jzo2o.orders.base.enums.OrderStatusEnum;
import com.jzo2o.orders.base.model.dto.OrderSnapshotDTO;
import com.jzo2o.orders.base.model.dto.OrderUpdateStatusDTO;
import com.jzo2o.orders.base.service.IOrdersCommonService;
import com.jzo2o.statemachine.core.*;
import org.springframework.stereotype.Component;

/** The payment success action owns the conditional business update. */
@Component("order_payed")
public class OrderPayedHandler implements StatusChangeHandler<OrderSnapshotDTO> {
    private final IOrdersCommonService orders;
    public OrderPayedHandler(IOrdersCommonService orders){this.orders=orders;}
    @Override public void handler(String bizId,StatusChangeEvent event,OrderSnapshotDTO snapshot){
        int changed=orders.updateStatus(OrderUpdateStatusDTO.builder().id(Long.valueOf(bizId))
                .originStatus(OrderStatusEnum.NO_PAY.getStatus()).targetStatus(OrderStatusEnum.DISPATCHING.getStatus())
                .payStatus(4).payTime(snapshot.getPayTime()).tradingOrderNo(snapshot.getTradingOrderNo())
                .transactionId(snapshot.getThirdOrderId()).tradingChannel(snapshot.getTradingChannel()).build());
        if(changed!=1)throw new IllegalStateException("支付事件处理失败，订单状态已变化");
    }
}
