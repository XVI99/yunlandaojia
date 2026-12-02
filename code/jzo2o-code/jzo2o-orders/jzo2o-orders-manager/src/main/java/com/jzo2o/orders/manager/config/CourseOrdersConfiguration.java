package com.jzo2o.orders.manager.config;

import cn.hutool.extra.spring.SpringUtil;
import com.jzo2o.api.market.CouponApi;
import com.jzo2o.orders.core.ShardingSeataDataSource;
import com.jzo2o.redis.helper.CacheHelper;
import com.zaxxer.hikari.HikariDataSource;
import java.util.*;
import javax.sql.DataSource;
import org.apache.shardingsphere.driver.api.yaml.YamlShardingSphereDataSourceFactory;
import org.springframework.beans.factory.annotation.*;
import org.springframework.cloud.openfeign.EnableFeignClients;
import org.springframework.context.annotation.*;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.data.redis.serializer.*;
import org.springframework.jdbc.core.JdbcTemplate;

/** Three course order databases, with Seata wrapping physical connections before SQL routing. */
@Configuration
@org.springframework.boot.context.properties.EnableConfigurationProperties(org.springframework.boot.autoconfigure.data.redis.RedisProperties.class)
@EnableFeignClients(clients={CouponApi.class,com.jzo2o.api.foundations.RegionApi.class,com.jzo2o.api.foundations.ServeApi.class,com.jzo2o.api.customer.ServeProviderApi.class,com.jzo2o.api.customer.InstitutionStaffApi.class,com.jzo2o.api.orders.OrdersHistoryApi.class})
@Import({com.jzo2o.orders.manager.handler.HistoryXxlJobHandler.class,com.jzo2o.xxl.job.config.XxlJobConfiguration.class,com.jzo2o.orders.base.service.impl.OrdersDiversionCommonServiceImpl.class,com.jzo2o.orders.base.service.impl.HistoryOrdersSyncCommonServiceImpl.class,com.jzo2o.orders.base.service.impl.HistoryOrdersServeSyncCommonServiceImpl.class,com.jzo2o.orders.manager.service.impl.OrdersCouponService.class,com.jzo2o.orders.manager.service.impl.OrdersTradeGateway.class})
public class CourseOrdersConfiguration {
    @Bean public com.jzo2o.redis.aspect.LockAspect orderLockAspect(org.redisson.api.RedissonClient locks){return new com.jzo2o.redis.aspect.LockAspect(locks);}
    @Bean(destroyMethod="shutdown") public org.redisson.api.RedissonClient orderLocks(@Value("${spring.redis.host}")String host,@Value("${spring.redis.port}")int port,@Value("${spring.redis.password}")String password){
        org.redisson.config.Config config=new org.redisson.config.Config();config.useSingleServer().setAddress("redis://"+host+":"+port).setPassword(password).setDatabase(8).setConnectionMinimumIdleSize(1).setConnectionPoolSize(8);return org.redisson.Redisson.create(config);
    }
    @Bean(destroyMethod="close") public CoursePools coursePools(@Value("${INFRA_HOST:192.168.101.68}")String host,
            @Value("${COURSE_ORDERS_DB_USER:${app.orders-db-user:${spring.datasource.username}}}")String user,
            @Value("${COURSE_ORDERS_DB_PASSWORD:${app.orders-db-password:${spring.datasource.password}}}")String password){return new CoursePools(host,user,password);}
    @Bean(destroyMethod="close") @Primary public DataSource dataSource(CoursePools pools)throws Exception{
        try(java.io.InputStream in=new ClassPathResource("shardingsphere-jdbc-dev.yml").getInputStream()){
            return YamlShardingSphereDataSourceFactory.createDataSource(pools.sources,in.readAllBytes());
        }
    }
    @Bean @Primary public JdbcTemplate jdbcTemplate(@Qualifier("dataSource")DataSource data){return new JdbcTemplate(data);}
    @Bean("catalogJdbc") public JdbcTemplate catalogJdbc(CoursePools pools){return new JdbcTemplate(pools.catalog);}
    @Bean public static SpringUtil springUtil(){return new SpringUtil();}
    @Bean public CacheHelper cacheHelper(){return new CacheHelper();}
    @Bean public com.baomidou.mybatisplus.extension.plugins.MybatisPlusInterceptor orderPagination(){
        com.baomidou.mybatisplus.extension.plugins.MybatisPlusInterceptor interceptor=new com.baomidou.mybatisplus.extension.plugins.MybatisPlusInterceptor();
        interceptor.addInnerInterceptor(new com.baomidou.mybatisplus.extension.plugins.inner.PaginationInnerInterceptor(com.baomidou.mybatisplus.annotation.DbType.MYSQL));return interceptor;
    }
    @Bean public org.springframework.data.redis.core.StringRedisTemplate stringRedisTemplate(RedisConnectionFactory factory){return new org.springframework.data.redis.core.StringRedisTemplate(factory);}
    @Bean("redisTemplate") @Primary public RedisTemplate<String,Object> redisTemplate(RedisConnectionFactory factory){
        RedisTemplate<String,Object> redis=new RedisTemplate<>();redis.setConnectionFactory(factory);
        redis.setKeySerializer(new StringRedisSerializer());redis.setValueSerializer(new GenericJackson2JsonRedisSerializer());
        redis.setHashKeySerializer(new GenericToStringSerializer(String.class));
        com.fasterxml.jackson.databind.ObjectMapper json=new com.fasterxml.jackson.databind.ObjectMapper();
        json.registerModule(new com.fasterxml.jackson.datatype.jsr310.JavaTimeModule());
        json.disable(com.fasterxml.jackson.databind.SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
        redis.setHashValueSerializer(new GenericJackson2JsonRedisSerializer(json));return redis;
    }
    @Bean public org.springframework.boot.autoconfigure.jackson.Jackson2ObjectMapperBuilderCustomizer courseJson(){return builder->{
        builder.serializerByType(Long.class,com.fasterxml.jackson.databind.ser.std.ToStringSerializer.instance);
        builder.simpleDateFormat("yyyy-MM-dd HH:mm:ss");
        builder.deserializers(new com.fasterxml.jackson.datatype.jsr310.deser.LocalDateTimeDeserializer(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")));
        builder.serializers(new com.fasterxml.jackson.datatype.jsr310.ser.LocalDateTimeSerializer(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")));
    };}
    public static class CoursePools implements AutoCloseable {
        final Map<String,DataSource> sources=new LinkedHashMap<>();final List<HikariDataSource> physical=new ArrayList<>();final HikariDataSource catalog;
        CoursePools(String host,String user,String password){
            for(int i=0;i<3;i++){
                HikariDataSource pool=pool(host,"jzo2o-orders-"+i,user,password);physical.add(pool);sources.put("jzo2o-orders-"+i,new ShardingSeataDataSource(pool));
            }
            catalog=pool(host,"jzo2o-foundations",user,password);physical.add(catalog);
        }
        static HikariDataSource pool(String host,String database,String user,String password){HikariDataSource p=new HikariDataSource();p.setJdbcUrl("jdbc:mysql://"+host+":3306/"+database+"?useUnicode=true&characterEncoding=UTF-8&serverTimezone=Asia/Shanghai");p.setUsername(user);p.setPassword(password);p.setMaximumPoolSize(8);p.setMinimumIdle(1);p.setPoolName(database);return p;}
        public void close(){for(HikariDataSource pool:physical)pool.close();}
    }
}
