package com.jzo2o.orders.core;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.zaxxer.hikari.HikariDataSource;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class OrderArchive implements AutoCloseable {
    private final JdbcTemplate source;private final TransactionTemplate tx;private final ObjectMapper json;
    private final HikariDataSource pool;private final JdbcTemplate history;
    OrderArchive(JdbcTemplate source,TransactionTemplate tx,ObjectMapper json,@Value("${app.archive-url}")String url,
                 @Value("${app.archive-user}")String user,@Value("${app.archive-password}")String password){
        this.source=source;this.tx=tx;this.json=json;
        if(url.isBlank()){pool=null;history=null;return;}
        pool=new HikariDataSource();pool.setJdbcUrl(url);pool.setUsername(user);pool.setPassword(password);
        pool.setMaximumPoolSize(2);pool.setMinimumIdle(1);pool.setConnectionTimeout(5000);pool.setPoolName("tidb-history");
        history=new JdbcTemplate(pool);history.setQueryTimeout(5);
        history.execute("CREATE TABLE IF NOT EXISTS order_history(id VARCHAR(36) PRIMARY KEY,user_id BIGINT NOT NULL,payload_json JSON NOT NULL,checksum CHAR(64) NOT NULL,archived_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,KEY ix_user(user_id,archived_at))");
    }
    public boolean enabled(){return history!=null;}
    public List<Map<String,Object>> list(long actor,int type){
        if(history==null)return Collections.emptyList();
        String where=type==4?"1=1":type==1?"user_id=?":"JSON_UNQUOTE(JSON_EXTRACT(payload_json,'$.provider_id'))=?";
        Object[] params=type==4?new Object[]{}:new Object[]{String.valueOf(actor)};
        List<Map<String,Object>> rows=new ArrayList<>();
        for(String value:history.queryForList("SELECT payload_json FROM order_history WHERE "+where+" ORDER BY archived_at DESC LIMIT 2000",String.class,params))
            try{rows.add(json.readValue(value,new TypeReference<Map<String,Object>>(){}));}catch(Exception e){throw new IllegalStateException("invalid archive",e);}
        return rows;
    }
    public Map<String,Object> find(String id){
        if(history==null)return null;
        List<String> rows=history.queryForList("SELECT payload_json FROM order_history WHERE id=?",String.class,id);
        if(rows.isEmpty())return null;
        try{return json.readValue(rows.get(0),new TypeReference<Map<String,Object>>(){});}catch(Exception e){throw new IllegalStateException("invalid archived order",e);}
    }
    public Map<String,Object> archive(String id){
        if(history==null)throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"TiDB archive is not configured");
        List<Map<String,Object>> rows=source.queryForList("SELECT * FROM f_orders WHERE id=?",id);
        if(rows.isEmpty()){
            if(source.queryForObject("SELECT COUNT(*) FROM f_archives WHERE order_id=?",Integer.class,id)>0)return Map.of("status","ALREADY_ARCHIVED","orderId",id);
            throw OrderService.reject(HttpStatus.NOT_FOUND,"active order not found");
        }
        Map<String,Object> order=rows.get(0);
        if(!"COMPLETED".equals(order.get("status")))throw OrderService.reject(HttpStatus.CONFLICT,"only completed orders may be archived");
        if(source.queryForObject("SELECT COUNT(*) FROM f_outbox WHERE order_id=? AND status<>'SENT'",Integer.class,id)>0)throw OrderService.reject(HttpStatus.CONFLICT,"order still has unsettled events");
        String payload;try{payload=json.writeValueAsString(new TreeMap<>(order));}catch(Exception e){throw new IllegalStateException(e);}
        String checksum=OrderService.hash(payload);
        history.update("INSERT IGNORE INTO order_history(id,user_id,payload_json,checksum) VALUES(?,?,?,?)",id,order.get("user_id"),payload,checksum);
        if(!checksum.equals(history.queryForObject("SELECT checksum FROM order_history WHERE id=?",String.class,id)))throw OrderService.reject(HttpStatus.CONFLICT,"archive checksum conflict; active row retained");
        // Verify the actual stored JSON, independent of the checksum column, before removing the active record.
        try{
            Map<String,Object> restored=find(id);
            Map<String,Object> expected=json.readValue(payload,new TypeReference<Map<String,Object>>(){});
            if(!restored.equals(expected))throw new IllegalStateException("archive read-back differs; active row retained");
        }catch(RuntimeException e){throw e;}catch(Exception e){throw new IllegalStateException(e);}
        tx.executeWithoutResult(t->{
            List<Map<String,Object>> current=source.queryForList("SELECT * FROM f_orders WHERE id=? FOR UPDATE",id);
            if(current.isEmpty())return;
            if(!Objects.equals(order.get("version"),current.get(0).get("version")))throw OrderService.reject(HttpStatus.CONFLICT,"order changed during archival");
            source.update("INSERT IGNORE INTO f_archives(order_id,user_id,checksum) VALUES(?,?,?)",id,order.get("user_id"),checksum);
            source.update("DELETE FROM f_orders WHERE id=? AND status='COMPLETED' AND version=?",id,order.get("version"));
        });
        return Map.of("status","ARCHIVED","orderId",id,"checksum",checksum);
    }
    @Override public void close(){if(pool!=null)pool.close();}
}
