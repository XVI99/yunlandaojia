package com.jzo2o.orders.core;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.redisson.api.RLock;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class PaymentGuardTest {
    @Test void sameWorkerThreadCannotReenterAnExistingSubmissionLease() throws Exception {
        CouponService coupons=mock(CouponService.class);RLock lock=mock(RLock.class);
        when(coupons.submissionLock("ORDERS:CREATE:LOCK:1:2")).thenReturn(lock);when(lock.isLocked()).thenReturn(true);
        assertThrows(ResponseStatusException.class,()->new OrderSubmissionGuard(coupons).acquire(1,2));
        verify(lock,never()).tryLock(anyLong(),anyLong(),any());verify(lock,never()).unlock();
    }
    @Test void orderProjectionRejectsMismatchedProviderEvidence(){
        Map<String,Object> p=Map.of("id","trade","order_id","order","amount_cents",500L);
        Map<String,Object> r=new HashMap<>(Map.of("tradingOrderNo","trade","productOrderNo","order","tradingAmount","5.00"));
        assertDoesNotThrow(()->OrderPayments.validate(p,r));
        r.put("tradingAmount","0.01");assertThrows(ResponseStatusException.class,()->OrderPayments.validate(p,r));
        r.put("tradingAmount","5.00");r.put("productOrderNo","another-order");assertThrows(ResponseStatusException.class,()->OrderPayments.validate(p,r));
    }
}
