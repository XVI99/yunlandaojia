package com.jzo2o.orders.core;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="app.runtime-role",havingValue="fulfillment",matchIfMissing=true)
@RestController @RequestMapping("/internal/business")
public class AdminBusinessController {
    private final DispatchService dispatch;private final BusinessService business;private final JdbcTemplate db;private final boolean faults;
    AdminBusinessController(DispatchService dispatch,BusinessService business,JdbcTemplate db,@Value("${app.faults-enabled}")boolean faults){this.dispatch=dispatch;this.business=business;this.db=db;this.faults=faults;}
    @PostMapping("/providers/{id}") public Object provider(@PathVariable long id,@RequestParam int type,@RequestBody Map<String,Object> body){return dispatch.saveProfile(id,type,body);}
    @GetMapping("/refunds/{id}") public Object refund(@PathVariable String id){return db.queryForList("SELECT * FROM f_refunds WHERE order_id=?",id);}
    @PostMapping("/refunds/{id}/retry") public Object retry(@PathVariable String id){business.retryRefund(id);return Map.of("requeued",true);}
    @PutMapping("/experiments/refunds/{id}") public Object fail(@PathVariable String id,@RequestParam boolean enabled){if(!faults)throw OrderService.reject(org.springframework.http.HttpStatus.FORBIDDEN,"fault injection disabled");db.update("INSERT INTO f_test_failures(entity_id,failure_type,enabled) VALUES(?,'REFUND',?) ON DUPLICATE KEY UPDATE enabled=VALUES(enabled)",id,enabled);return Map.of("updated",true);}
}
