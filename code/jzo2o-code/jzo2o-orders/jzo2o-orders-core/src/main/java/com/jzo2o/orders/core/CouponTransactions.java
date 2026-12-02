package com.jzo2o.orders.core;

import io.seata.core.context.RootContext;
import io.seata.tm.api.GlobalTransaction;
import io.seata.tm.api.GlobalTransactionContext;
import java.util.function.Supplier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

/** Programmatic global boundary also covers scheduled calls, which do not pass through an AOP proxy. */
@Component
public class CouponTransactions {
    private final boolean enabled;
    public CouponTransactions(@Value("${app.remote-coupons:false}") boolean enabled){this.enabled=enabled;}
    public <T> T execute(String name,Supplier<T> action){
        if(!enabled||RootContext.inGlobalTransaction())return action.get();
        GlobalTransaction transaction=GlobalTransactionContext.getCurrentOrCreate();
        try{transaction.begin(60000,name);}
        catch(Exception e){throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"优惠券事务服务暂不可用");}
        try{
            T result=action.get();
            transaction.commit();
            return result;
        }catch(Throwable failure){
            // ShardingSphere chains driver commit failures through nextException,
            // which a normal cause-only stack trace otherwise hides.
            for(Throwable cause=failure;cause!=null;cause=cause.getCause()){
                if(cause instanceof java.sql.SQLException){
                    java.sql.SQLException next=((java.sql.SQLException)cause).getNextException();
                    for(int i=0;next!=null&&i<5;i++,next=next.getNextException())
                        org.slf4j.LoggerFactory.getLogger(getClass()).warn("Coupon transaction driver failure: {}",next.getMessage());
                }
            }
            try{transaction.rollback();}catch(Exception rollback){failure.addSuppressed(rollback);}
            if(failure instanceof RuntimeException)throw (RuntimeException)failure;
            if(failure instanceof Error)throw (Error)failure;
            throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"优惠券事务提交失败，请稍后查询订单结果");
        }
    }
}
