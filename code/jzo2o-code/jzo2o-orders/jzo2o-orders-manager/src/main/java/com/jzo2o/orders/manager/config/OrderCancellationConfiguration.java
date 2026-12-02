package com.jzo2o.orders.manager.config;
import java.util.Map;
import com.jzo2o.orders.manager.strategy.*;
import com.jzo2o.orders.manager.service.impl.OrdersLifecycleService;
import com.jzo2o.orders.base.enums.OrderStatusChangeEventEnum;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.annotation.*;
@Configuration
public class OrderCancellationConfiguration {
 @Bean public OrderCancelStrategyManager orderCancelStrategyManager(Map<String,OrderCancelStrategy> strategies){return new OrderCancelStrategyManager(strategies);}
 private OrderCancelStrategy close(ObjectProvider<OrdersLifecycleService> service,OrderStatusChangeEventEnum event){return dto->service.getObject().finishCancellation(dto,event);}
 @Bean("1:NO_PAY") public OrderCancelStrategy userUnpaid(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CANCEL);}
 @Bean("1:DISPATCHING") public OrderCancelStrategy userDispatch(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CLOSE_DISPATCHING_ORDER);}
 @Bean("1:NO_SERVE") public OrderCancelStrategy userUnserved(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CLOSE_NO_SERVE_ORDER);}
 @Bean("4:DISPATCHING") public OrderCancelStrategy operationDispatch(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CLOSE_DISPATCHING_ORDER);}
 @Bean("4:NO_SERVE") public OrderCancelStrategy operationUnserved(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CLOSE_NO_SERVE_ORDER);}
 @Bean("4:SERVING") public OrderCancelStrategy operationServing(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CLOSE_SERVING_ORDER);}
 @Bean("4:FINISHED") public OrderCancelStrategy operationFinished(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CLOSE_FINISHED_ORDER);}
 @Bean("0:NO_PAY") public OrderCancelStrategy systemUnpaid(ObjectProvider<OrdersLifecycleService> s){return close(s,OrderStatusChangeEventEnum.CANCEL);}
}
