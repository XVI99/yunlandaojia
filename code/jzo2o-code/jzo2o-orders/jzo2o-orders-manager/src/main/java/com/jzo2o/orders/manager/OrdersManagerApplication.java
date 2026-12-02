package com.jzo2o.orders.manager;

import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.transaction.annotation.EnableTransactionManagement;

/**
 * @author itcast
 */
@SpringBootApplication(scanBasePackages = "com.jzo2o.orders.manager.config")
@org.mybatis.spring.annotation.MapperScan({"com.jzo2o.orders.base.mapper","com.jzo2o.statemachine.mapper"})
@org.springframework.context.annotation.Import({
        com.jzo2o.orders.manager.service.impl.OrdersCreateServiceImpl.class,
        com.jzo2o.orders.manager.service.impl.OrdersManagerServiceImpl.class,
        com.jzo2o.orders.manager.service.impl.OrdersLifecycleService.class,
        com.jzo2o.orders.manager.controller.consumer.ConsumerOrdersController.class,
        com.jzo2o.orders.manager.controller.OrderOperationsController.class,
        com.jzo2o.orders.manager.controller.CourseDiagnosisController.class,
        com.jzo2o.orders.base.config.OrderStateMachine.class,
        com.jzo2o.orders.base.config.OrderHandlersConfiguration.class,
        com.jzo2o.orders.base.handler.OrderPayedHandler.class,
        com.jzo2o.orders.base.service.impl.OrdersCommonServiceImpl.class,
        com.jzo2o.statemachine.persist.StateMachinePersisterImpl.class,
        com.jzo2o.statemachine.snapshot.BizSnapshotServiceImpl.class,
        com.jzo2o.orders.core.CourseIdentity.class,
        com.jzo2o.orders.core.AccessControl.class,
        com.jzo2o.orders.core.ApiErrors.class
})
@Slf4j
@EnableTransactionManagement
public class OrdersManagerApplication {
    public static void main(String[] args) {
        java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone("Asia/Shanghai"));
        new SpringApplicationBuilder(OrdersManagerApplication.class)
                .build(args)
                .run(args);
        log.info("家政服务-订单管理微服务启动");
    }
}
