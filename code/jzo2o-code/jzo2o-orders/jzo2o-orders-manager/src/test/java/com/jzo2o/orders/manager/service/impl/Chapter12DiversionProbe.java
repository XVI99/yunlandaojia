package com.jzo2o.orders.manager.service.impl;

import com.jzo2o.orders.manager.OrdersManagerApplication;
import com.jzo2o.orders.base.model.domain.Orders;
import com.jzo2o.orders.base.service.IOrdersDiversionCommonService;
import java.time.LocalDateTime;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.jdbc.core.JdbcTemplate;

/** Opt-in live probe. Invokes the real course diversion bean, never a payment endpoint. */
public class Chapter12DiversionProbe {
    public static void main(String[] args){
        TimeZone.setDefault(TimeZone.getTimeZone("Asia/Shanghai"));
        try(ConfigurableApplicationContext context=new SpringApplicationBuilder(OrdersManagerApplication.class).web(WebApplicationType.NONE).run(args)){
            JdbcTemplate db=context.getBean(JdbcTemplate.class);
            JdbcTemplate catalog=context.getBean("catalogJdbc",JdbcTemplate.class);
            IOrdersDiversionCommonService service=context.getBean(IOrdersDiversionCommonService.class);
            Map<String,Object> item=catalog.queryForList("SELECT id,serve_item_id FROM serve WHERE city_code='010' AND sale_status=2 LIMIT 1").get(0);
            long base=2_611_100_000_000_000_000L+Math.abs(System.nanoTime()%10_000_000L);
            try{
                for(int near=0;near<2;near++){
                    Orders order=new Orders();order.setId(base+near);order.setUserId(9_999_999_001L);
                    order.setServeId(((Number)item.get("id")).longValue());order.setServeItemId(((Number)item.get("serve_item_id")).longValue());
                    order.setCityCode("010");order.setServeAddress("chapter12-diversion-probe");order.setLon(116.4);order.setLat(39.9);
                    order.setPayStatus(4);order.setOrdersStatus(100);order.setPayTime(LocalDateTime.now());
                    order.setServeStartTime(LocalDateTime.now().plusHours(near==1?1:24));order.setPurNum(1);order.setRealPayAmount(BigDecimal.TEN);
                    service.diversion(order);
                    if(db.queryForObject("SELECT COUNT(*) FROM orders_seize WHERE id=?",Integer.class,order.getId())!=1)throw new AssertionError("Missing seize pool row");
                    if(db.queryForObject("SELECT COUNT(*) FROM orders_dispatch WHERE id=?",Integer.class,order.getId())!=near)throw new AssertionError("Wrong dispatch branch");
                    System.out.println("PASS actual course diversion: "+(near==1?"near-start enters both pools":"tomorrow enters seize only"));
                    service.diversion(order);
                    if(db.queryForObject("SELECT COUNT(*) FROM orders_seize WHERE id=?",Integer.class,order.getId())!=1)throw new AssertionError("Non-idempotent diversion");
                }
            }finally{
                for(long id:new long[]{base,base+1}){db.update("DELETE FROM orders_seize WHERE id=?",id);db.update("DELETE FROM orders_dispatch WHERE id=?",id);}
            }
            System.out.println("Chapter12 real diversion probe passed; fixture rows removed.");
        }
    }
}
