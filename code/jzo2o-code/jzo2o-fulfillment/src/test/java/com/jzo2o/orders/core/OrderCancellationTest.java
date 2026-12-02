package com.jzo2o.orders.core;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.TransactionStatus;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class OrderCancellationTest {
    final JdbcTemplate db=mock(JdbcTemplate.class);
    final OrderPayments payments=mock(OrderPayments.class);
    final CourseCoupons courseCoupons=mock(CourseCoupons.class);
    final TransactionTemplate tx=mock(TransactionTemplate.class);
    OrderCancelStrategyManager manager(){
        return new OrderCancelStrategyManager(db,tx,payments,courseCoupons,List.of(
                new CommonUserNoPayOrderCancelStrategy(),new CommonUserDispatchingOrderCancelStrategy(),
                new CommonUserNoServeOrderCancelStrategy(),new OperationDispatchingOrderCancelStrategy(),
                new OperationNoServeOrderCancelStrategy(),new OperationServingOrderCancelStrategy(),
                new OperationFinishedOrderCancelStrategy(),new SystemNoPayOrderCancelStrategy(),
                new ProviderReleaseOrderCancelStrategy()));
    }
    @Test void enforcesTheDocumentedRoleStateMatrix(){
        OrderCancelStrategyManager manager=manager();
        for(String state:List.of("PENDING_PAYMENT","PENDING","READY","ASSIGNED"))assertNotNull(manager.select(1,state));
        for(String state:List.of("SERVING","COMPLETED"))assertThrows(ResponseStatusException.class,()->manager.select(1,state));
        for(String state:List.of("PENDING","READY","ASSIGNED","SERVING","COMPLETED"))assertNotNull(manager.select(4,state));
        assertThrows(ResponseStatusException.class,()->manager.select(4,"PENDING_PAYMENT"));
        assertNotNull(manager.select(0,"PENDING_PAYMENT"));
        assertThrows(ResponseStatusException.class,()->manager.select(0,"READY"));
        assertThrows(ResponseStatusException.class,()->manager.select(2,"SERVING"));
    }
    @Test void ownershipIsCheckedIndependentlyOfRoleState(){
        Map<String,Object> row=Map.of("user_id",10L,"provider_id",20L);
        assertThrows(ResponseStatusException.class,()->OrderCancelStrategyManager.authorize(row,Map.of(),new CourseIdentity.Identity(11,1)));
        assertDoesNotThrow(()->OrderCancelStrategyManager.authorize(row,Map.of(),new CourseIdentity.Identity(10,1)));
        assertDoesNotThrow(()->OrderCancelStrategyManager.authorize(row,Map.of(),new CourseIdentity.Identity(0,0,"系统定时任务")));
        assertThrows(ResponseStatusException.class,()->OrderCancelStrategyManager.authorize(row,Map.of(),new CourseIdentity.Identity(1,0)));
    }
    @SuppressWarnings("unchecked")
    void arrange(String state){
        doAnswer(i->{((Consumer<TransactionStatus>)i.getArgument(0)).accept(mock(TransactionStatus.class));return null;}).when(tx).executeWithoutResult(any());
        Map<String,Object> row=Map.of("id","o","user_id",10L,"status",state,"created_at",Timestamp.from(Instant.now().minusSeconds(1000)));
        when(db.queryForList("SELECT * FROM f_order_details WHERE order_id=? FOR UPDATE","o")).thenReturn(List.of(Map.of("pay_status","UNPAID")));
        when(db.queryForList("SELECT * FROM f_orders WHERE id=? FOR UPDATE","o")).thenReturn(List.of(row));
        when(db.queryForMap("SELECT * FROM f_orders WHERE id=?","o")).thenReturn(row);
        when(db.queryForMap("SELECT * FROM f_order_details WHERE order_id=?","o")).thenReturn(Map.of("pay_status","UNPAID"));
        when(db.update(anyString(),any(),any(),any())).thenReturn(1);
    }
    @Test void forbiddenCancellationDoesNotCloseThePayment(){
        arrange("SERVING");
        assertThrows(ResponseStatusException.class,()->manager().cancel("o",new CourseIdentity.Identity(10,1),"取消"));
        verifyNoInteractions(payments);
        verify(db,never()).update(startsWith("INSERT INTO f_cancellations"),any(Object[].class));
    }
    @Test void systemCancellationWritesSystemIdentityAndName(){
        arrange("PENDING_PAYMENT");manager().cancel("o",new CourseIdentity.Identity(0,0,"系统定时任务"),"支付超时自动取消");
        verify(db).update(startsWith("INSERT INTO f_cancellations"),eq("o"),eq(0L),eq(0),eq("系统定时任务"),eq("支付超时自动取消"),eq("PENDING_PAYMENT"),eq("CANCEL"));
        verify(courseCoupons).release("o");
    }
    @Test void repeatedCancellationDoesNotWriteAnotherAudit(){
        arrange("CANCELLED");manager().cancel("o",new CourseIdentity.Identity(10,1),"取消");
        verifyNoInteractions(payments);
        verify(db,never()).update(anyString(),any(Object[].class));
    }
    @Test void systemAuditIsSavedWhenClosingTradeAlreadyCancelledOrder(){
        arrange("PENDING_PAYMENT");
        doAnswer(i->{
            when(db.queryForMap("SELECT * FROM f_orders WHERE id=?","o"))
                    .thenReturn(Map.of("status","CANCELLED"));
            return null;
        }).when(payments).beforeCancel("o");
        manager().cancel("o",new CourseIdentity.Identity(0,0,"系统定时任务"),"支付超时自动取消");
        verify(db).update(startsWith("INSERT INTO f_cancellations"),eq("o"),eq(0L),eq(0),eq("系统定时任务"),eq("支付超时自动取消"),eq("PENDING_PAYMENT"),eq("CANCEL"));
    }
    @Test void expiryKeepsPaymentDiscoveredDuringTradeClose(){
        arrange("PENDING_PAYMENT");
        doAnswer(i->{
            when(db.queryForMap("SELECT * FROM f_orders WHERE id=?","o")).thenReturn(Map.of("status","PENDING"));
            when(db.queryForMap("SELECT * FROM f_order_details WHERE order_id=?","o")).thenReturn(Map.of("pay_status","PAID"));
            return null;
        }).when(payments).beforeCancel("o");
        manager().cancel("o",new CourseIdentity.Identity(0,0,"系统定时任务"),"支付超时自动取消");
        verify(db,never()).update(anyString(),any(Object[].class));
    }
    @Test void jwtDisplayNameSupportsPlainAndEncodedNames(){
        assertEquals("张三",CourseIdentity.userName("张三"));
        assertEquals("张三",CourseIdentity.userName(Base64.getEncoder().encodeToString("张三".getBytes(java.nio.charset.StandardCharsets.UTF_8))));
    }
}
