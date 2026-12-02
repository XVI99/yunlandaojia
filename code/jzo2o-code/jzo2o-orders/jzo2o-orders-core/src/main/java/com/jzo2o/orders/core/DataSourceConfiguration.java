package com.jzo2o.orders.core;

import com.zaxxer.hikari.HikariDataSource;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import javax.sql.DataSource;
import org.apache.shardingsphere.driver.api.yaml.YamlShardingSphereDataSourceFactory;
import org.springframework.beans.factory.annotation.*;
import org.springframework.context.annotation.*;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.init.ResourceDatabasePopulator;

@Configuration
public class DataSourceConfiguration {
    @Bean(destroyMethod="close")
    HikariDataSource physicalDataSource(@Value("${spring.datasource.url}")String url,
                                       @Value("${spring.datasource.username}")String user,@Value("${spring.datasource.password}")String password){
        HikariDataSource pool=new HikariDataSource();pool.setJdbcUrl(url);pool.setUsername(user);pool.setPassword(password);
        pool.setMaximumPoolSize(12);pool.setMinimumIdle(2);pool.setPoolName("fulfillment-physical");pool.setConnectionInitSql("SET time_zone = '+00:00'");
        new ResourceDatabasePopulator(new ClassPathResource("schema.sql")).execute(pool);
        JdbcTemplate schema = new JdbcTemplate(pool);
        if(schema.queryForObject("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='f_order_details' AND column_name='service_json'",Integer.class)==0){
            schema.execute("ALTER TABLE f_order_details ADD COLUMN service_json JSON NULL");
        }
        for(String definition:new String[]{"mode VARCHAR(20) NOT NULL DEFAULT 'LEGACY_SIMULATOR'","transaction_id VARCHAR(100) NULL"}){
            String column=definition.split(" ")[0];
            if(schema.queryForObject("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='f_payments' AND column_name=?",Integer.class,column)==0)
                schema.execute("ALTER TABLE f_payments ADD COLUMN "+definition);
        }
        for(String[] definition:new String[][]{
                {"f_cancellations","actor_name","VARCHAR(100) NOT NULL DEFAULT ''"},
                {"f_refunds","refund_no","VARCHAR(36) NULL"},
                {"f_refunds","refund_id","VARCHAR(100) NULL"},
                {"f_coupon_activity","status","INT NOT NULL DEFAULT 1"},
                {"f_coupon_activity","updated_at","DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)"},
                {"f_coupon_claim","status","INT NOT NULL DEFAULT 1"},
                {"f_coupon_claim","user_name","VARCHAR(100) NULL"},
                {"f_coupon_claim","user_phone","VARCHAR(30) NULL"},
                {"f_coupon_claim","use_time","DATETIME(6) NULL"},
                {"f_coupon_claim","updated_at","DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)"}}){
            if(schema.queryForObject("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=? AND column_name=?",Integer.class,definition[0],definition[1])==0)
                schema.execute("ALTER TABLE "+definition[0]+" ADD COLUMN "+definition[1]+" "+definition[2]);
        }
        schema.update("INSERT IGNORE INTO f_refund_tasks(order_id) SELECT order_id FROM f_refunds WHERE status IN ('PENDING','FAILED')");
        schema.execute("CREATE TABLE IF NOT EXISTS f_migrations(id VARCHAR(80) PRIMARY KEY,applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)");
        if(schema.queryForObject("SELECT COUNT(*) FROM f_migrations WHERE id='coupon_lifecycle_v1'",Integer.class)==0){
            schema.update("UPDATE f_coupon_activity a LEFT JOIN f_activity_details d ON d.activity_id=a.id SET a.status=CASE WHEN a.enabled=0 THEN 4 WHEN d.expires_at<=NOW() THEN 3 WHEN d.starts_at<=NOW() THEN 2 ELSE 1 END");
            schema.update("UPDATE f_coupon_claim c LEFT JOIN f_coupon_activity a ON a.id=c.activity_id LEFT JOIN f_coupon_validity v ON v.activity_id=c.activity_id AND v.user_id=c.user_id LEFT JOIN f_coupon_usage u ON u.activity_id=c.activity_id AND u.user_id=c.user_id LEFT JOIN f_order_details od ON od.order_id=u.order_id SET c.status=CASE WHEN u.status='USED' THEN 2 WHEN a.status=4 THEN 4 WHEN v.expires_at<=NOW() THEN 3 ELSE 1 END,c.use_time=IF(u.status='USED',od.paid_at,NULL)");
            schema.update("INSERT IGNORE INTO f_migrations(id) VALUES('coupon_lifecycle_v1')");
        }
        return pool;
    }
    @Bean(destroyMethod="close") @Primary
    DataSource dataSource(@Qualifier("physicalDataSource")HikariDataSource pool,@Value("${app.order-sharding}")boolean enabled,
                         @Value("${app.remote-coupons:false}")boolean remoteCoupons) throws Exception{
        DataSource transactional=remoteCoupons?new ShardingSeataDataSource(pool):pool;
        if(!enabled)return transactional;
        JdbcTemplate db=new JdbcTemplate(pool);
        db.execute("CREATE TABLE IF NOT EXISTS f_migrations(id VARCHAR(80) PRIMARY KEY,applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)");
        for(int i=0;i<3;i++)db.execute("CREATE TABLE IF NOT EXISTS f_orders_"+i+" LIKE f_orders");
        if(db.queryForObject("SELECT COUNT(*) FROM f_migrations WHERE id='order_sharding_v1'",Integer.class)==0){
            for(int i=0;i<3;i++)db.update("INSERT IGNORE INTO f_orders_"+i+" SELECT * FROM f_orders WHERE MOD(user_id,3)=?",i);
            db.update("INSERT IGNORE INTO f_migrations(id) VALUES('order_sharding_v1')");
        }
        try(java.io.InputStream in=new ClassPathResource("sharding.yml").getInputStream()){
            return YamlShardingSphereDataSourceFactory.createDataSource(Map.of("ds0",transactional),in.readAllBytes());
        }
    }
    @Bean @Primary
    JdbcTemplate jdbcTemplate(@Qualifier("dataSource")DataSource ds){return new JdbcTemplate(ds);}
    @Bean
    JdbcTemplate catalogJdbc(@Qualifier("physicalDataSource")HikariDataSource ds){return new JdbcTemplate(ds);}
}
