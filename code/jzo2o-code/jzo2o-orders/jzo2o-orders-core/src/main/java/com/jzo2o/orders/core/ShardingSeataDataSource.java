package com.jzo2o.orders.core;

import com.zaxxer.hikari.HikariDataSource;
import io.seata.rm.datasource.DataSourceProxy;

/** Expose standard JDBC properties to ShardingSphere 5.4's datasource introspector. */
public final class ShardingSeataDataSource extends DataSourceProxy {
    private final HikariDataSource pool;
    public ShardingSeataDataSource(HikariDataSource pool){super(pool);this.pool=pool;}
    public String getUrl(){return pool.getJdbcUrl();}
    public String getUsername(){return pool.getUsername();}
    public String getPassword(){return pool.getPassword();}
}
