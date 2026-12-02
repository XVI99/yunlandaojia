package com.jzo2o.orders.core;

import org.springframework.stereotype.Component;

abstract class ClosingOrderCancelStrategy implements OrderCancelStrategy {
    public void cancel(OrderCancelStrategyManager.Context context) { context.close(); }
}

@Component("1:NO_PAY")
class CommonUserNoPayOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "1:PENDING_PAYMENT"; }
}
@Component("1:DISPATCHING")
class CommonUserDispatchingOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "1:PENDING,1:READY"; }
}
@Component("1:NO_SERVE")
class CommonUserNoServeOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "1:ASSIGNED"; }
}
@Component("4:DISPATCHING")
class OperationDispatchingOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "4:PENDING,4:READY"; }
}
@Component("4:NO_SERVE")
class OperationNoServeOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "4:ASSIGNED"; }
}
@Component("4:SERVING")
class OperationServingOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "4:SERVING"; }
}
@Component("4:FINISHED")
class OperationFinishedOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "4:COMPLETED"; }
}
@Component("0:NO_PAY")
class SystemNoPayOrderCancelStrategy extends ClosingOrderCancelStrategy {
    public String key() { return "0:PENDING_PAYMENT"; }
    public void cancel(OrderCancelStrategyManager.Context context) {
        BusinessService.require(BusinessService.instant(context.order.get("created_at"))
                .isBefore(java.time.Instant.now().minusSeconds(900)), "order has not expired");
        context.close();
    }
}
@Component
class ProviderReleaseOrderCancelStrategy implements OrderCancelStrategy {
    public String key() { return "2:ASSIGNED,3:ASSIGNED"; }
    public void cancel(OrderCancelStrategyManager.Context context) { context.release(); }
}
