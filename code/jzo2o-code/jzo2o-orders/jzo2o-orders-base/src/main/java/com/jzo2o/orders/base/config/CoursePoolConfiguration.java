package com.jzo2o.orders.base.config;
import com.zaxxer.hikari.HikariDataSource;
import io.seata.rm.datasource.DataSourceProxy;
import java.util.*;
import javax.sql.DataSource;
import org.apache.shardingsphere.driver.api.yaml.YamlShardingSphereDataSourceFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.*;
import org.springframework.core.io.ClassPathResource;
/** Reuses the course three-database routing rules for seize and dispatch. */
@Configuration
@ConditionalOnProperty(name="app.course-order-pools",havingValue="true")
@Import({OrderStateMachine.class,OrderHandlersConfiguration.class})
public class CoursePoolConfiguration {
 @Bean(destroyMethod="close") public Pools coursePools(@Value("${INFRA_HOST:192.168.101.68}") String host,@Value("${COURSE_ORDERS_DB_USER}") String user,@Value("${COURSE_ORDERS_DB_PASSWORD}") String password){return new Pools(host,user,password);}
 @Bean(destroyMethod="close") @Primary public DataSource dataSource(Pools pools)throws Exception{
  try(java.io.InputStream in=new ClassPathResource("shardingsphere-jdbc-dev.yml").getInputStream()){return YamlShardingSphereDataSourceFactory.createDataSource(pools.sources,in.readAllBytes());}
 }
 public static class Pools implements AutoCloseable {
  final Map<String,DataSource> sources=new LinkedHashMap<>();final List<HikariDataSource> physical=new ArrayList<>();
  Pools(String host,String user,String password){for(int i=0;i<3;i++){
   HikariDataSource p=new HikariDataSource();p.setJdbcUrl("jdbc:mysql://"+host+":3306/jzo2o-orders-"+i+"?useUnicode=true&characterEncoding=UTF-8&serverTimezone=Asia/Shanghai");p.setUsername(user);p.setPassword(password);p.setMaximumPoolSize(6);p.setMinimumIdle(1);physical.add(p);sources.put("jzo2o-orders-"+i,new RoutedSeataPool(p));}}
  public void close(){physical.forEach(HikariDataSource::close);}
 }
 public static class RoutedSeataPool extends DataSourceProxy {
  private final HikariDataSource pool;
  public RoutedSeataPool(HikariDataSource pool){super(pool);this.pool=pool;}
  public String getUrl(){return pool.getJdbcUrl();}public String getUsername(){return pool.getUsername();}public String getPassword(){return pool.getPassword();}
 }
}
