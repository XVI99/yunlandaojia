package com.jzo2o.orders.core;

import com.xxl.job.core.executor.impl.XxlJobSpringExecutor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Configuration
@ConditionalOnProperty(name="app.jobs.scheduler",havingValue="xxl")
@org.springframework.boot.autoconfigure.condition.ConditionalOnExpression("'${app.runtime-role:fulfillment}' == 'fulfillment'")
class OrderJobConfiguration {
    @Bean
    XxlJobSpringExecutor orderExecutor(@Value("${app.jobs.admin-addresses}")String admin,
            @Value("${app.jobs.token}")String token,@Value("${app.jobs.address:}")String address,
            @Value("${app.jobs.port:11526}")int port,@Value("${app.jobs.app-name:jzo2o-fulfillment}")String name){
        if(admin.isBlank()||token.isBlank())throw new IllegalArgumentException("XXL-JOB requires an admin address and access token");
        XxlJobSpringExecutor executor=new XxlJobSpringExecutor();executor.setAdminAddresses(admin);
        executor.setAccessToken(token);executor.setAppname(name);executor.setPort(port);
        if(!address.isBlank())executor.setAddress(address);
        executor.setLogPath(".runtime/xxl-job");executor.setLogRetentionDays(14);return executor;
    }
}

@Component
@ConditionalOnProperty(name="app.jobs.scheduler",havingValue="local",matchIfMissing=true)
class LocalOrderSchedules {
    private final OrdersHandler handler;
    LocalOrderSchedules(OrdersHandler handler){this.handler=handler;}
    @Scheduled(fixedDelay=2000,initialDelay=5000)
    public void refunds(){handler.handleRefundOrders();}
    @Scheduled(fixedDelay=30000,initialDelay=15000)
    public void expire(){handler.cancelOverTimePayOrder();}
    @Scheduled(fixedDelay=10000,initialDelay=5000)
    public void activities(){handler.updateActivityStatus();handler.processExpireCoupon();}
}
