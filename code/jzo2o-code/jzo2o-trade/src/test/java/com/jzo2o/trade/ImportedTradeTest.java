package com.jzo2o.trade;

import com.jzo2o.api.trade.dto.request.NativePayReqDTO;
import com.jzo2o.api.trade.enums.PayChannelEnum;
import com.jzo2o.trade.controller.inner.NativePayController;
import com.jzo2o.trade.controller.inner.RefundRecordController;
import com.jzo2o.trade.handler.BeforePayHandler;
import com.jzo2o.trade.model.domain.Trading;
import com.jzo2o.trade.model.domain.RefundRecord;
import com.jzo2o.trade.service.BasicPayService;
import com.jzo2o.trade.service.NativePayService;
import com.jzo2o.trade.service.TradingService;
import com.jzo2o.trade.service.impl.NativePayServiceImpl;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import org.redisson.api.RLock;
import org.redisson.api.RedissonClient;
import org.springframework.test.util.ReflectionTestUtils;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class ImportedTradeTest {
    @Test void nativePaymentPreservesRequestedAmount() {
        NativePayService service=mock(NativePayService.class);
        NativePayController controller=new NativePayController();
        ReflectionTestUtils.setField(controller,"nativePayService",service);
        NativePayReqDTO input=new NativePayReqDTO();
        input.setTradingAmount(new BigDecimal("80.00"));input.setProductOrderNo(1001L);
        input.setTradingChannel(PayChannelEnum.WECHAT_PAY);
        when(service.createDownLineTrading(eq(false),any())).thenAnswer(a->a.getArgument(1));
        assertEquals(new BigDecimal("80.00"),controller.createDownLineTrading(input).getTradingAmount());
    }

    @Test void refundPreservesRequestedAmount() {
        BasicPayService service=mock(BasicPayService.class);
        RefundRecordController controller=new RefundRecordController();
        ReflectionTestUtils.setField(controller,"basicPayService",service);
        when(service.refundTrading(anyLong(),any())).thenReturn(new RefundRecord());
        controller.refundTrading(1001L,new BigDecimal("80.00"));
        verify(service).refundTrading(1001L,new BigDecimal("80.00"));
    }

    @Test void waitingCreatorUsesTransactionCreatedByLockOwner() throws Exception {
        NativePayServiceImpl service=new NativePayServiceImpl();
        RedissonClient redis=mock(RedissonClient.class);RLock lock=mock(RLock.class);
        TradingService trading=mock(TradingService.class);BeforePayHandler before=mock(BeforePayHandler.class);
        ReflectionTestUtils.setField(service,"redissonClient",redis);
        ReflectionTestUtils.setField(service,"tradingService",trading);
        ReflectionTestUtils.setField(service,"beforePayHandler",before);
        when(redis.getFairLock(anyString())).thenReturn(lock);
        when(lock.tryLock(anyLong(),any())).thenReturn(true);when(lock.isHeldByCurrentThread()).thenReturn(true);
        Trading request=new Trading();request.setProductAppId("app");request.setProductOrderNo(1001L);request.setTradingChannel("WECHAT_PAY");
        Trading existing=new Trading();existing.setTradingOrderNo(2001L);
        when(trading.queryDuringTrading("app",1001L,"WECHAT_PAY")).thenReturn(null,existing);
        assertSame(existing,service.createDownLineTrading(false,request));
        verify(trading,never()).save(any());verifyNoInteractions(before);verify(lock).unlock();
    }

    @Test void lockFailureDoesNotUnlockAnotherOwner() throws Exception {
        NativePayServiceImpl service=new NativePayServiceImpl();
        RedissonClient redis=mock(RedissonClient.class);RLock lock=mock(RLock.class);
        ReflectionTestUtils.setField(service,"redissonClient",redis);
        ReflectionTestUtils.setField(service,"tradingService",mock(TradingService.class));
        when(redis.getFairLock(anyString())).thenReturn(lock);when(lock.tryLock(anyLong(),any())).thenReturn(false);
        Trading request=new Trading();request.setProductAppId("app");request.setProductOrderNo(1001L);
        assertThrows(com.jzo2o.common.expcetions.CommonException.class,()->service.createDownLineTrading(false,request));
        verify(lock,never()).unlock();
    }
}
