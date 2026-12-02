package com.jzo2o.orders.manager.service.impl;

import com.jzo2o.orders.base.config.OrderStateMachine;
import com.jzo2o.orders.base.enums.OrderStatusChangeEventEnum;
import com.jzo2o.orders.base.model.domain.Orders;
import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.config.OrderCancellationConfiguration;
import com.jzo2o.orders.manager.service.IOrdersManagerService;
import com.jzo2o.orders.manager.strategy.*;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/** Only the external trade gateway is mocked; these tests do not assert a real refund. */
class OrderCancellationUnitTest {
    private final IOrdersManagerService orders=mock(IOrdersManagerService.class);
    private final OrderStateMachine machine=mock(OrderStateMachine.class);
    private final JdbcTemplate db=mock(JdbcTemplate.class);
    private final OrdersTradeGateway trade=mock(OrdersTradeGateway.class);
    private OrdersLifecycleService lifecycle;
    private OrderCancelStrategyManager strategies;
    private Orders order;

    @BeforeEach void setup(){
        ObjectProvider<OrdersLifecycleService> provider=mock(ObjectProvider.class);
        OrderCancellationConfiguration c=new OrderCancellationConfiguration();
        Map<String,OrderCancelStrategy> map=new HashMap<>();
        map.put("1:NO_PAY",c.userUnpaid(provider));map.put("1:DISPATCHING",c.userDispatch(provider));
        map.put("1:NO_SERVE",c.userUnserved(provider));map.put("4:DISPATCHING",c.operationDispatch(provider));
        map.put("4:NO_SERVE",c.operationUnserved(provider));map.put("4:SERVING",c.operationServing(provider));
        map.put("4:FINISHED",c.operationFinished(provider));map.put("0:NO_PAY",c.systemUnpaid(provider));
        strategies=new OrderCancelStrategyManager(map);
        lifecycle=new OrdersLifecycleService(orders,machine,db,mock(OrdersCouponService.class),trade,strategies);
        org.springframework.test.util.ReflectionTestUtils.setField(lifecycle,"diversion",mock(com.jzo2o.orders.base.service.IOrdersDiversionCommonService.class));
        when(provider.getObject()).thenReturn(lifecycle);
        order=new Orders();order.setId(123L);order.setUserId(1001L);order.setOrdersStatus(0);
        order.setPayStatus(2);order.setCreateTime(LocalDateTime.now().minusMinutes(16));
        order.setRealPayAmount(BigDecimal.TEN);
        when(orders.queryById(123L)).thenReturn(order);
        when(machine.getCurrentSnapshot("123")).thenReturn("{\"userId\":1001}");
    }

    @Test void roleAndStateMatrixRejectsEveryUnsupportedCombination(){
        Map<Integer,Set<Integer>> allowed=Map.of(0,Set.of(0),1,Set.of(0,100,200),
                4,Set.of(100,200,300,500));
        for(int role:new int[]{0,1,2,3,4})for(int state:new int[]{0,100,200,300,400,500,600,700}){
            if(allowed.getOrDefault(role,Set.of()).contains(state))assertNotNull(strategies.select(role,state));
            else assertThrows(ResponseStatusException.class,()->strategies.select(role,state));
        }
    }

    @Test void paidUserCancellationWritesRefundIntentBeforeReturning(){
        order.setOrdersStatus(100);order.setPayStatus(4);order.setTradingOrderNo(456L);
        lifecycle.cancel(123L,new CourseIdentity.Identity(1001,1),"用户取消");
        verify(db).update(startsWith("INSERT INTO orders_refund"),eq(123L),eq(456L),eq(BigDecimal.TEN));
        verify(machine).changeStatus(eq(1001L),eq("123"),eq(OrderStatusChangeEventEnum.CLOSE_DISPATCHING_ORDER),any());
        verifyNoInteractions(trade);
    }

    @Test void processingRefundStaysPendingAndBothTerminalResultsRemovePendingRow(){
        order.setOrdersStatus(700);order.setPayStatus(4);order.setTradingOrderNo(456L);order.setRefundStatus(1);
        for(int status:new int[]{1,2,3}){
            clearInvocations(db);
            when(trade.refund(456L,BigDecimal.TEN)).thenReturn(new HashMap<>(Map.of("refundStatus",status,"refundNo",789L,"refundId","external-reference")));
            lifecycle.refund(123L);
            if(status==1)verify(db,never()).update(eq("DELETE FROM orders_refund WHERE id=?"),eq(123L));
            else verify(db).update(eq("DELETE FROM orders_refund WHERE id=?"),eq(123L));
        }
    }

    @Test void paymentWonDuringTimeoutCloseDoesNotCancelOrCreateRefund(){
        order.setTradingOrderNo(456L);
        when(trade.close(456L)).thenReturn(new HashMap<>(Map.of("productOrderNo",123L,"tradingAmount",BigDecimal.TEN,
                "tradingState",4,"transactionId","external-reference","tradingOrderNo",456L,"tradingChannel","ALI_PAY")));
        doAnswer(invocation->{order.setOrdersStatus(100);order.setPayStatus(4);return null;})
                .when(machine).changeStatus(eq(1001L),eq("123"),eq(OrderStatusChangeEventEnum.PAYED),any());
        lifecycle.cancel(123L,new CourseIdentity.Identity(0,0),"支付超时");
        verify(machine).changeStatus(eq(1001L),eq("123"),eq(OrderStatusChangeEventEnum.PAYED),any());
        verify(db,never()).update(startsWith("INSERT INTO orders_canceled"),any(Object[].class));
        verify(db,never()).update(startsWith("INSERT INTO orders_refund"),any(Object[].class));
    }
}
