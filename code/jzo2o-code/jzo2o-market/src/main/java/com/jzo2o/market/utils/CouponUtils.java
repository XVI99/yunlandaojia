package com.jzo2o.market.utils;

import com.jzo2o.market.model.domain.Coupon;

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * 优惠券相关工具
 */
public class CouponUtils {

    /**
     * 计算优惠金额
     *
     * @param coupon 优惠券
     * @param totalAmount 订单金额
     * @return
     */
    public static BigDecimal calDiscountAmount(Coupon coupon, BigDecimal totalAmount) {
        // 满减优惠: 直接取数据库存的优惠金额
        if (Integer.valueOf(1).equals(coupon.getType())) {
            //满减金额
            BigDecimal amountCondition = coupon.getAmountCondition();
            //优惠金额
            BigDecimal discountAmount = coupon.getDiscountAmount();
            //如果订单金额小于满减金额不满足优惠条件
            if(totalAmount.compareTo(amountCondition) < 0 ){
                return BigDecimal.ZERO;
            }
            return discountAmount;
        } else {//折扣优惠 取订单金额 *（1-折扣率）
            //折扣率
            Integer discountRate = coupon.getDiscountRate();
            //折扣率非法
            if(discountRate==null || discountRate>=100 || discountRate<=0) return BigDecimal.ZERO;
            //优惠金额
            BigDecimal payable = totalAmount.multiply(BigDecimal.valueOf(discountRate))
                    .divide(BigDecimal.valueOf(100), 2, RoundingMode.HALF_UP);
            return totalAmount.subtract(payable);
        }
    }
}
