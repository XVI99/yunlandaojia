package com.jzo2o.market.utils;

import com.baomidou.mybatisplus.core.metadata.OrderItem;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.jzo2o.common.expcetions.BadRequestException;
import com.jzo2o.common.model.dto.PageQueryDTO;
import com.jzo2o.market.model.domain.Activity;
import java.util.Map;

public final class MarketPaging {
    private MarketPaging() {}
    private static final Map<String,String> ACTIVITY = Map.of(
        "id","id","name","name","type","type","status","status",
        "totalNum","total_num","createTime","create_time","updateTime","update_time",
        "distributeStartTime","distribute_start_time","distributeEndTime","distribute_end_time");
    private static final Map<String,String> COUPON = Map.of(
        "id","id","status","status","createTime","create_time","updateTime","update_time",
        "validityTime","validity_time","useTime","use_time");
    public static <T> Page<T> page(PageQueryDTO dto, Class<T> type) {
        if (dto.getPageNo() == null || dto.getPageNo() < 1 || dto.getPageNo() > 1000000
                || dto.getPageSize() == null || dto.getPageSize() < 1 || dto.getPageSize() > 100)
            throw new BadRequestException("页码必须大于0，每页条数须在1至100之间");
        Page<T> p = new Page<>(dto.getPageNo(),dto.getPageSize());
        Map<String,String> fields = type == Activity.class ? ACTIVITY : COUPON;
        add(p, fields, dto.getOrderBy1(), dto.getIsAsc1());
        add(p, fields, dto.getOrderBy2(), dto.getIsAsc2());
        // Stable secondary order prevents pagination drift for equal timestamps.
        p.addOrder(OrderItem.desc("id"));
        return p;
    }
    private static void add(Page<?> page, Map<String,String> fields, String name, Boolean asc) {
        if (name == null || name.isBlank()) return;
        String column = fields.get(name);
        if (column == null) throw new BadRequestException("不支持的排序字段");
        page.addOrder(Boolean.TRUE.equals(asc) ? OrderItem.asc(column) : OrderItem.desc(column));
    }
}

