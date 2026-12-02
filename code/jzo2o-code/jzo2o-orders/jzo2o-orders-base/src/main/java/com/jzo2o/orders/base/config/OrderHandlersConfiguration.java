package com.jzo2o.orders.base.config;

import com.jzo2o.orders.base.model.dto.OrderSnapshotDTO;
import com.jzo2o.orders.base.model.dto.OrderUpdateStatusDTO;
import com.jzo2o.orders.base.service.IOrdersCommonService;
import com.jzo2o.statemachine.core.*;
import org.springframework.context.annotation.*;

@Configuration
public class OrderHandlersConfiguration {
    @Bean(name={"order_dispatch","order_start_serve","order_complete_serve","order_cancel","order_serve_provider_cancel",
            "order_close_dispatching_order","order_close_no_serve_order","order_close_serving_order","order_close_finished_order"})
    public StatusChangeHandler<OrderSnapshotDTO> orderStatusHandler(IOrdersCommonService orders){
        return (id,event,snapshot)->{
            if(orders.updateStatus(OrderUpdateStatusDTO.builder().id(Long.valueOf(id)).originStatus(event.getSourceStatus().getStatus())
                    .targetStatus(event.getTargetStatus().getStatus()).refundStatus(snapshot.getRefundStatus()).build())!=1)
                throw new IllegalStateException("订单状态已变化，无法执行当前事件");
        };
    }
}
