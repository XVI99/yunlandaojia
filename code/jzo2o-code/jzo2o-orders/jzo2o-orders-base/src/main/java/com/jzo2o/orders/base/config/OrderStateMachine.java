package com.jzo2o.orders.base.config;

import com.jzo2o.orders.base.enums.OrderStatusEnum;
import com.jzo2o.orders.base.model.dto.OrderSnapshotDTO;
import com.jzo2o.statemachine.AbstractStateMachine;
import com.jzo2o.statemachine.persist.StateMachinePersister;
import com.jzo2o.statemachine.snapshot.BizSnapshotService;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** Course order state machine; its persistence and snapshots join the caller's order transaction. */
@Component
public class OrderStateMachine extends AbstractStateMachine<OrderSnapshotDTO> {
    private final RedisTemplate redis;
    @javax.annotation.Resource private com.jzo2o.orders.base.service.IHistoryOrdersSyncCommonService historyOrdersSyncService;
    public OrderStateMachine(StateMachinePersister persister,BizSnapshotService snapshots,RedisTemplate redis){super(persister,snapshots,redis);this.redis=redis;}
    @Override protected String getName(){return "order";}
    @Override protected OrderStatusEnum getInitState(){return OrderStatusEnum.NO_PAY;}
    @Override protected void postProcessor(OrderSnapshotDTO snapshot){
        if(java.util.Arrays.asList(500,600,700).contains(snapshot.getOrdersStatus()))historyOrdersSyncService.writeHistorySync(snapshot.getId());
        Runnable evict=()->{if(snapshot.getUserId()!=null)redis.opsForHash().delete("CACHE_ORDERS:PAGE_QUERY:PAGE_"+snapshot.getUserId(),snapshot.getId().toString());};
        if(TransactionSynchronizationManager.isSynchronizationActive())TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization(){@Override public void afterCommit(){evict.run();}});
        else evict.run();
    }
}
