package com.jzo2o.fulfillment;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication(scanBasePackages="com.jzo2o.orders.core")
@org.mybatis.spring.annotation.MapperScan(basePackages="com.jzo2o.orders.core",annotationClass=org.apache.ibatis.annotations.Mapper.class)
@EnableScheduling
public class FulfillmentApplication {
    public static void main(String[] args) {
        // JDBC 和 ShardingSphere 的 DATETIME 转换必须与数据库会话一致。
        // 业务展示及预约输入仍在 BusinessService 中显式使用 Asia/Shanghai。
        java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone("UTC"));
        SpringApplication.run(FulfillmentApplication.class, args);
    }
}
