package com.jzo2o.orders.core;

import com.xxl.job.core.handler.annotation.XxlJob;
import org.springframework.stereotype.Component;

/** Both scheduling modes invoke the same transactional business entry points. */
@Component
public class OrdersHandler {
    @org.springframework.beans.factory.annotation.Autowired private ActivityService marketing;
    private final BusinessService business;
    OrdersHandler(BusinessService business){this.business=business;}
    @XxlJob("handleRefundOrders")
    public void handleRefundOrders(){business.refunds();}
    @XxlJob("cancelOverTimePayOrder")
    public void cancelOverTimePayOrder(){business.expireUnpaid();}
    @XxlJob("updateActivityStatus")
    public void updateActivityStatus(){marketing.updateStatus();}
    @XxlJob("processExpireCoupon")
    public void processExpireCoupon(){marketing.expireCoupons();}
}
