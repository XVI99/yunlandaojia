package com.jzo2o.market.handler;

import com.jzo2o.market.service.IActivityService;
import com.jzo2o.market.service.ICouponService;
import com.xxl.job.core.handler.annotation.XxlJob;
import org.springframework.stereotype.Component;

@Component
public class XxlJobHandler {
    private final IActivityService activities;
    private final ICouponService coupons;
    private final com.jzo2o.market.service.CouponClaimService claims;
    public XxlJobHandler(IActivityService activities, ICouponService coupons,com.jzo2o.market.service.CouponClaimService claims) {
        this.activities=activities; this.coupons=coupons;this.claims=claims;
    }
    // Let errors propagate so XXL-JOB reports failure and applies its retry policy.
    @XxlJob("updateActivityStatus")
    public void updateActivityStatus() { activities.updateStatus(); }
    @XxlJob("processExpireCoupon")
    public void processExpireCoupon() { coupons.processExpireCoupon(); }
    @XxlJob("activityPreheat")
    public void activityPreHeat(){activities.preHeat();}
    @XxlJob("seizeCouponSyncJob")
    public void seizeCouponSyncJob(){claims.synchronize();}
}

