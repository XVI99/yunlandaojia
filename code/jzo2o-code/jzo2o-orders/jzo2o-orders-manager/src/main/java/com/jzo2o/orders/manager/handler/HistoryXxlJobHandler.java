package com.jzo2o.orders.manager.handler;

import com.jzo2o.api.orders.OrdersHistoryApi;
import com.xxl.job.core.handler.annotation.XxlJob;
import io.seata.spring.annotation.GlobalTransactional;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.util.*;
import java.util.stream.Collectors;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/** Course hot-data cleanup follows confirmation that the IDs exist in the cold tables. */
@Component
public class HistoryXxlJobHandler {
    private final JdbcTemplate db;private final OrdersHistoryApi history;
    public HistoryXxlJobHandler(JdbcTemplate db,OrdersHistoryApi history){this.db=db;this.history=history;}
    @XxlJob("deleteFinishedOrders") @GlobalTransactional @Transactional(rollbackFor=Exception.class)
    public void deleteFinishedOrders(){
        List<Map<String,Object>> rows=db.queryForList("SELECT id,user_id,orders_status,sort_time FROM history_orders_sync WHERE sort_time<CURRENT_DATE() ORDER BY id LIMIT 1000");
        if(rows.isEmpty())return;
        List<Long> ids=rows.stream().map(r->((Number)r.get("id")).longValue()).collect(Collectors.toList());
        Set<Long> confirmed=new HashSet<>(history.batchGetSyncedOrdersIds(ids));
        for(Map<String,Object> row:rows){
            long id=((Number)row.get("id")).longValue(),user=((Number)row.get("user_id")).longValue();
            if(!confirmed.contains(id))continue;
            List<Map<String,Object>> hot=db.queryForList("SELECT orders_status,refund_status,update_time FROM orders WHERE id=? AND user_id=? FOR UPDATE",id,user);
            if(!hot.isEmpty()){
                Map<String,Object> current=hot.get(0);int status=((Number)current.get("orders_status")).intValue();
                LocalDateTime cutoff=dateTime(row.get("sort_time")).minusDays(15);
                if(!Arrays.asList(500,600,700).contains(status)||status!=((Number)row.get("orders_status")).intValue()
                        ||dateTime(current.get("update_time")).isAfter(cutoff)
                        ||Integer.valueOf(1).equals(current.get("refund_status")))continue;
                db.update("DELETE FROM orders WHERE id=? AND user_id=?",id,user);
            }
            db.update("DELETE FROM history_orders_sync WHERE id=?",id);
        }
    }
    private static LocalDateTime dateTime(Object value){return value instanceof LocalDateTime?(LocalDateTime)value:((Timestamp)value).toLocalDateTime();}
    @XxlJob("deleteFinishedOrdersServe") @GlobalTransactional @Transactional(rollbackFor=Exception.class)
    public void deleteFinishedOrdersServe(){
        List<Map<String,Object>> rows=db.queryForList("SELECT id,serve_provider_id FROM history_orders_serve_sync WHERE sort_time<CURRENT_DATE() ORDER BY id LIMIT 1000");
        if(rows.isEmpty())return;
        List<Long> ids=rows.stream().map(r->((Number)r.get("id")).longValue()).collect(Collectors.toList());
        Set<Long> confirmed=new HashSet<>(history.batchGetSyncedOrdersServeIds(ids));
        for(Map<String,Object> row:rows){
            long id=((Number)row.get("id")).longValue();if(!confirmed.contains(id))continue;
            db.update("DELETE FROM orders_serve WHERE id=? AND serve_provider_id=? AND serve_status IN (3,4)",id,row.get("serve_provider_id"));
            db.update("DELETE FROM history_orders_serve_sync WHERE id=?",id);
        }
    }
}
