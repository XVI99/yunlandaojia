package com.jzo2o.market.utils;

import com.jzo2o.market.model.domain.Coupon;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;

class CouponUtilsTest {
    @Test void fixedDiscountStartsAtThreshold() {
        Coupon c=new Coupon();c.setType(1);c.setAmountCondition(new BigDecimal("100.00"));
        c.setDiscountAmount(new BigDecimal("20.00"));
        assertEquals(0,CouponUtils.calDiscountAmount(c,new BigDecimal("99.99")).signum());
        assertEquals(new BigDecimal("20.00"),CouponUtils.calDiscountAmount(c,new BigDecimal("100.00")));
    }
    @Test void roundPayableBeforeSubtractingDiscount() {
        Coupon c=new Coupon();c.setType(2);c.setDiscountRate(50);
        assertEquals(new BigDecimal("0.02"),CouponUtils.calDiscountAmount(c,new BigDecimal("0.05")));
        c.setDiscountRate(85);
        assertEquals(new BigDecimal("15.00"),CouponUtils.calDiscountAmount(c,new BigDecimal("99.99")));
    }
    @Test void invalidRatesNeverCreateDiscount() {
        Coupon c=new Coupon();c.setType(2);
        for(Integer rate:new Integer[]{null,0,100,101,-1}) {
            c.setDiscountRate(rate);
            assertEquals(0,CouponUtils.calDiscountAmount(c,new BigDecimal("20.00")).signum());
        }
    }
}
