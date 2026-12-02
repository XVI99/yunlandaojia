package com.jzo2o.orders.manager.controller;

import com.jzo2o.orders.base.model.domain.Orders;
import com.jzo2o.orders.base.enums.OrderStatusEnum;
import com.jzo2o.orders.manager.service.IOrdersManagerService;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Read-only evidence from the course's actual order/state/service tables. */
@RestController
@RequestMapping("/internal/diagnostics")
public class CourseDiagnosisController {
    private final IOrdersManagerService orders;
    private final JdbcTemplate db;
    public CourseDiagnosisController(IOrdersManagerService orders, JdbcTemplate db) {
        this.orders=orders; this.db=db;
    }
    @GetMapping("/health") public Object health() {
        return Map.of("status","UP","schema","course-v1","order_id_format","Long","recovery_supported",false);
    }
    @GetMapping("/orders/{id}") public Object evidence(@PathVariable Long id) {
        if(id<=0) throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"订单编号须为正整数");
        Orders row=orders.queryById(id);
        if(row==null) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"当前订单不存在，请在当前订单列表中选择编号；历史订单暂不支持诊断");
        Map<String,Object> order=new LinkedHashMap<>();
        order.put("id",id.toString());
        OrderStatusEnum status=OrderStatusEnum.codeOf(row.getOrdersStatus());
        order.put("status",status==null?"UNKNOWN":status.getCode());
        order.put("status_code",row.getOrdersStatus());
        order.put("pay_status",row.getPayStatus());order.put("refund_status",row.getRefundStatus());
        order.put("created_at",row.getCreateTime());order.put("updated_at",row.getUpdateTime());
        order.put("payment_overdue",row.getOrdersStatus()==0 && row.getCreateTime()!=null && row.getCreateTime().plusMinutes(15).isBefore(java.time.LocalDateTime.now()));
        order.put("appointment_elapsed",row.getServeStartTime()!=null && row.getServeStartTime().isBefore(java.time.LocalDateTime.now()));
        Map<String,Object> course=new LinkedHashMap<>();
        course.put("states",db.queryForList("SELECT id,state,biz_id FROM state_persister WHERE state_machine_name='order' AND biz_id=?",id.toString()));
        course.put("services",db.queryForList("SELECT id,orders_id,serve_status FROM orders_serve WHERE orders_id=?",id));
        course.put("seize",db.queryForList("SELECT id,is_time_out FROM orders_seize WHERE id=?",id));
        course.put("dispatch",db.queryForList("SELECT id,is_transfer_manual FROM orders_dispatch WHERE id=?",id));
        course.put("refund_tasks",db.queryForList("SELECT id FROM orders_refund WHERE id=?",id));
        return Map.of("schema","course-v1","order",order,"course",course,
                "events",List.of(),"consumed",List.of(),"fulfillment",List.of(),
                "unsupported_evidence",List.of("outbox","consumer_receipts","payment_gateway_result"));
    }
}
