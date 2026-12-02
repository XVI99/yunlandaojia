package com.jzo2o.market.config;

import org.redisson.Redisson;
import org.redisson.api.RedissonClient;
import org.redisson.config.Config;
import org.springframework.boot.autoconfigure.data.redis.RedisProperties;
import org.springframework.context.annotation.*;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Configuration
@org.springframework.cloud.openfeign.EnableFeignClients(clients=com.jzo2o.api.customer.CommonUserApi.class)
public class ClaimConfiguration {
    @Bean(name="syncThreadPool",destroyMethod="shutdown") public java.util.concurrent.ThreadPoolExecutor syncThreadPool(com.jzo2o.redis.properties.RedisSyncProperties properties){
        return new java.util.concurrent.ThreadPoolExecutor(1,properties.getQueueNum(),120,java.util.concurrent.TimeUnit.SECONDS,new java.util.concurrent.SynchronousQueue<>(),new java.util.concurrent.ThreadPoolExecutor.DiscardPolicy());
    }

    @Bean public org.springframework.data.redis.core.StringRedisTemplate stringRedisTemplate(org.springframework.data.redis.connection.RedisConnectionFactory factory){
        return new org.springframework.data.redis.core.StringRedisTemplate(factory);
    }
    @Bean public TransactionTemplate transactionTemplate(PlatformTransactionManager manager){return new TransactionTemplate(manager);}
    // The shared component hardcodes database 0. Coupons must use the same DB as pending/stock.
    @Bean(destroyMethod="shutdown") public RedissonClient redissonClient(RedisProperties p){
        Config c=new Config();c.setThreads(2).setNettyThreads(2);
        c.useSingleServer().setAddress("redis://"+p.getHost()+":"+p.getPort())
            .setPassword(p.getPassword()).setDatabase(p.getDatabase())
            .setConnectionMinimumIdleSize(1).setConnectionPoolSize(6)
            .setSubscriptionConnectionMinimumIdleSize(1).setSubscriptionConnectionPoolSize(2);
        return Redisson.create(c);
    }
}
