package com.jzo2o.orders.manager.config;

import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.service.impl.OrdersLifecycleService;
import java.util.Map;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import com.xxl.job.core.handler.annotation.XxlJob;

/** Operates only on numeric orders submitted by this application, through its state machine. */
@Slf4j
@Configuration

@ConditionalOnProperty(name="app.orders-jobs.enabled",havingValue="true",matchIfMissing=true)
public class CourseOrderJobs {
    private final JdbcTemplate db;
    private final OrdersLifecycleService lifecycle;
    public CourseOrderJobs(JdbcTemplate db,OrdersLifecycleService lifecycle){this.db=db;this.lifecycle=lifecycle;}

    @XxlJob("cancelOverTimePayOrder")
    public void cancelOverTimePayOrder(){
        for(Map<String,Object> row:db.queryForList("SELECT o.id FROM orders o JOIN orders_submission s ON s.id=o.id WHERE o.orders_status=0 AND o.pay_status=2 AND o.create_time<DATE_SUB(NOW(),INTERVAL 15 MINUTE) LIMIT 100")){
            long id=((Number)row.get("id")).longValue();
            try{lifecycle.cancel(id,new CourseIdentity.Identity(0,0),"超时未支付，系统取消");}
            catch(Exception e){log.warn("课程订单超时取消稍后重试: {} ({})",id,e.getClass().getSimpleName());}
        }
    }

    @XxlJob("handleRefundOrders")
    public void handleRefundOrders(){
        for(Map<String,Object> row:db.queryForList("SELECT r.id FROM orders_refund r JOIN orders_submission s ON s.id=r.id ORDER BY r.create_time LIMIT 100")){
            long id=((Number)row.get("id")).longValue();
            try{lifecycle.refund(id);}
            catch(Exception e){log.warn("课程订单退款稍后重试: {} ({})",id,e.getClass().getSimpleName());}
        }
    }
}
