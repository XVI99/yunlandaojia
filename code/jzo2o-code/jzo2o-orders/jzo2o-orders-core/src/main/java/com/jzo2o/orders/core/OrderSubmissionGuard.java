package com.jzo2o.orders.core;

import java.util.concurrent.TimeUnit;
import org.redisson.api.RLock;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

@Component
class OrderSubmissionGuard {
    private final CouponService coupons;
    OrderSubmissionGuard(CouponService coupons){this.coupons=coupons;}
    RLock acquire(long user,long serve){
        RLock lock=coupons.submissionLock("ORDERS:CREATE:LOCK:"+user+":"+serve);
        try{
            // Redisson locks are reentrant: reject an existing lock even when a pooled request
            // happens to reuse its owner thread. Successful submissions retain a 30-second lease.
            if(lock.isLocked()||!lock.tryLock(0,30,TimeUnit.SECONDS))throw OrderService.reject(HttpStatus.CONFLICT,"请勿重复下单，请在30秒后重试");
            return lock;
        }catch(InterruptedException e){Thread.currentThread().interrupt();throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"下单被中断，请重试");}
    }
}
