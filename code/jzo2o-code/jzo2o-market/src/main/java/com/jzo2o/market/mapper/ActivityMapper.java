package com.jzo2o.market.mapper;

import com.jzo2o.market.model.domain.Activity;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;

/**
 * <p>
 *  Mapper 接口
 * </p>
 *
 * @author itcast
 * @since 2023-09-16
 */
public interface ActivityMapper extends BaseMapper<Activity> {
    @org.apache.ibatis.annotations.Select("SELECT NOW()")
    java.time.LocalDateTime databaseTime();
    @org.apache.ibatis.annotations.Select("SELECT * FROM activity WHERE id=#{id} AND is_deleted=0 FOR UPDATE")
    Activity lockById(@org.apache.ibatis.annotations.Param("id") Long id);
    @org.apache.ibatis.annotations.Update("UPDATE activity SET status=4,update_time=NOW() WHERE id=#{id} AND status IN(1,2) AND is_deleted=0")
    int revoke(@org.apache.ibatis.annotations.Param("id") Long id);
    @org.apache.ibatis.annotations.Update("UPDATE activity SET status=2,update_time=NOW() WHERE status=1 AND distribute_start_time<=NOW() AND distribute_end_time>NOW() AND is_deleted=0")
    int startDue();
    @org.apache.ibatis.annotations.Update("UPDATE activity SET status=3,update_time=NOW() WHERE status IN(1,2) AND distribute_end_time<=NOW() AND is_deleted=0")
    int expireDue();
}
