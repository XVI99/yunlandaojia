package com.jzo2o.orders.manager.service;

import cn.hutool.extra.spring.SpringUtil;
import cn.hutool.json.JSONUtil;
import com.jzo2o.orders.base.config.OrderStateMachine;
import com.jzo2o.orders.base.enums.*;
import com.jzo2o.orders.base.handler.OrderPayedHandler;
import com.jzo2o.orders.base.model.dto.*;
import com.jzo2o.orders.base.service.IOrdersCommonService;
import com.jzo2o.statemachine.persist.StateMachinePersister;
import com.jzo2o.statemachine.snapshot.BizSnapshotService;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.*;
import org.junit.jupiter.api.*;
import org.mockito.ArgumentCaptor;
import org.springframework.context.support.GenericApplicationContext;
import org.springframework.data.redis.core.*;
import org.springframework.transaction.support.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/** Exercises the real course state machine and payment handler; no live payment calls. */
class OrderStateMachineUnitTest {
    private final long orderId=2611080000000000001L;
    private final Map<String,String> states=new HashMap<>();
    private final Map<String,String> snapshots=new HashMap<>();
    private final StateMachinePersister persister=mock(StateMachinePersister.class);
    private final BizSnapshotService history=mock(BizSnapshotService.class);
    private final IOrdersCommonService orders=mock(IOrdersCommonService.class);
    private final RedisTemplate redis=mock(RedisTemplate.class);
    private final HashOperations hashes=mock(HashOperations.class);
    private GenericApplicationContext context;
    private OrderStateMachine machine;

    @BeforeEach void prepare(){
        when(redis.opsForHash()).thenReturn(hashes);
        when(persister.getCurrentState(anyString(),anyString())).thenAnswer(i->states.get(i.getArgument(1)));
        doAnswer(i->{states.put(i.getArgument(1),((com.jzo2o.statemachine.core.StatusDefine)i.getArgument(2)).getCode());return null;}).when(persister).init(anyString(),anyString(),any());
        doAnswer(i->{states.put(i.getArgument(1),((com.jzo2o.statemachine.core.StatusDefine)i.getArgument(2)).getCode());return null;}).when(persister).persist(anyString(),anyString(),any());
        doAnswer(i->{snapshots.put(i.getArgument(2)+":"+((com.jzo2o.statemachine.core.StatusDefine)i.getArgument(3)).getCode(),i.getArgument(4));return null;}).when(history).save(anyLong(),anyString(),anyString(),any(),anyString());
        when(history.findLastSnapshotByBizIdAndState(anyString(),anyString(),anyString())).thenAnswer(i->snapshots.get(i.getArgument(1)+":"+i.getArgument(2)));
        when(orders.updateStatus(any())).thenReturn(1);
        context=new GenericApplicationContext();
        context.getBeanFactory().registerSingleton("order_payed",new OrderPayedHandler(orders));context.refresh();
        new SpringUtil().setApplicationContext(context);
        machine=new OrderStateMachine(persister,history,redis);
        org.springframework.test.util.ReflectionTestUtils.setField(machine,"historyOrdersSyncService",mock(com.jzo2o.orders.base.service.IHistoryOrdersSyncCommonService.class));
    }
    @AfterEach void close(){
        if(TransactionSynchronizationManager.isSynchronizationActive())TransactionSynchronizationManager.clearSynchronization();
        context.close();
    }
    private void start(){
        machine.start(1001L,Long.toString(orderId),OrderSnapshotDTO.builder().id(orderId).userId(1001L)
                .ordersStatus(0).contactsName("测试用户").realPayAmount(BigDecimal.TEN).build());
    }
    @Test void paymentRunsBusinessHandlerAndKeepsPreviousSnapshotFields(){
        start();
        machine.changeStatus(1001L,Long.toString(orderId),OrderStatusChangeEventEnum.PAYED,
                OrderSnapshotDTO.builder().payTime(LocalDateTime.of(2026,11,8,10,0)).tradingOrderNo(123L).thirdOrderId("provider-transaction").payStatus(4).build());
        ArgumentCaptor<OrderUpdateStatusDTO> update=ArgumentCaptor.forClass(OrderUpdateStatusDTO.class);
        verify(orders).updateStatus(update.capture());
        assertEquals(0,update.getValue().getOriginStatus());assertEquals(100,update.getValue().getTargetStatus());
        assertEquals(4,update.getValue().getPayStatus());
        assertEquals("DISPATCHING",machine.getCurrentState(Long.toString(orderId)));
        OrderSnapshotDTO latest=JSONUtil.toBean(machine.getCurrentSnapshot(Long.toString(orderId)),OrderSnapshotDTO.class);
        assertEquals("测试用户",latest.getContactsName());assertEquals(1001L,latest.getUserId());
        assertEquals(100,latest.getOrdersStatus());assertEquals(4,latest.getPayStatus());
        assertEquals("provider-transaction",latest.getThirdOrderId());assertEquals(2,snapshots.size());
    }
    @Test void invalidEventCannotRunAHandlerOrAppendASnapshot(){
        start();
        assertThrows(com.jzo2o.common.expcetions.CommonException.class,()->machine.changeStatus(1001L,Long.toString(orderId),OrderStatusChangeEventEnum.START_SERVE,OrderSnapshotDTO.builder().build()));
        assertEquals("NO_PAY",machine.getCurrentState(Long.toString(orderId)));
        assertEquals(1,snapshots.size());verifyNoInteractions(orders);
    }
    @Test void failedConditionalOrderUpdateDoesNotAdvanceState(){
        start();when(orders.updateStatus(any())).thenReturn(0);
        assertThrows(IllegalStateException.class,()->machine.changeStatus(1001L,Long.toString(orderId),OrderStatusChangeEventEnum.PAYED,OrderSnapshotDTO.builder().payStatus(4).build()));
        assertEquals("NO_PAY",machine.getCurrentState(Long.toString(orderId)));assertEquals(1,snapshots.size());
    }
    @Test void cacheEvictionWaitsForCommitIncludingMetadataSnapshots(){
        start();clearInvocations(redis,hashes);
        TransactionSynchronizationManager.initSynchronization();
        machine.saveSnapshot(1001L,Long.toString(orderId),OrderStatusEnum.NO_PAY,OrderSnapshotDTO.builder().id(orderId).userId(1001L).ordersStatus(0).build());
        verify(redis,never()).delete(anyString());verify(hashes,never()).delete(any(),any());
        for(TransactionSynchronization sync:TransactionSynchronizationManager.getSynchronizations())sync.afterCommit();
        verify(redis).delete("JZ_STATE_MACHINE:order:"+orderId);
        verify(hashes).delete("CACHE_ORDERS:PAGE_QUERY:PAGE_1001",Long.toString(orderId));
    }
}
