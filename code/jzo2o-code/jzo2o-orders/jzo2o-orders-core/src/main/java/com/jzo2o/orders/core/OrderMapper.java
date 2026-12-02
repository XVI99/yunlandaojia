package com.jzo2o.orders.core;

import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import java.util.Map;
import org.apache.ibatis.annotations.*;

@Mapper
public interface OrderMapper extends BaseMapper<OrderMapper.OrderRow> {
    @TableName("f_orders") class OrderRow {
        @TableId public String id;
        public Long userId;
        public String status;
        public Integer version;
    }
    @Select("SELECT * FROM f_orders WHERE id=#{id}")
    Map<String,Object> getOrder(@Param("id") String id);
}
