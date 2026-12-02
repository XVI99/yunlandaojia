package com.jzo2o.market.mapper;

import com.jzo2o.market.model.domain.Coupon;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;

/**
 * <p>
 *  Mapper 接口
 * </p>
 *
 * @author itcast
 * @since 2023-09-16
 */
public interface CouponMapper extends BaseMapper<Coupon> {
    java.util.List<com.jzo2o.market.model.dto.response.CountResDTO> countByActivityIdList(
        @org.apache.ibatis.annotations.Param("activityIdList") java.util.List<Long> ids);
    @org.apache.ibatis.annotations.Update("UPDATE coupon SET status=4,update_time=NOW() WHERE activity_id=#{id} AND status=1 AND is_deleted=0")
    int voidUnused(@org.apache.ibatis.annotations.Param("id") Long id);
    @org.apache.ibatis.annotations.Update("UPDATE coupon SET status=3,update_time=NOW() WHERE status=1 AND validity_time<=NOW() AND is_deleted=0")
    int expireUnused();
}
