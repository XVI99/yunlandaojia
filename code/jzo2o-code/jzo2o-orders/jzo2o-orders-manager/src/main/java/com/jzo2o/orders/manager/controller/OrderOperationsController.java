package com.jzo2o.orders.manager.controller;
import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.service.impl.OrdersLifecycleService;
import java.util.*;
import javax.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.*;
@RestController
public class OrderOperationsController {
    private final OrdersLifecycleService orders;
    public OrderOperationsController(OrdersLifecycleService orders){this.orders=orders;}
    static Object ok(Object value){return Map.of("code",200,"msg","成功","data",value);}
    @GetMapping("/orders-manager/operation/orders/page") public Object page(@RequestParam Map<String,String> query,HttpServletRequest r){return ok(orders.operationPage(CourseIdentity.current(r),query));}
    @GetMapping("/orders-manager/operation/orders/aggregation/{id}") public Object detail(@PathVariable Long id,HttpServletRequest r){return ok(Map.of("orderInfo",orders.detail(id,CourseIdentity.current(r))));}
    @PutMapping("/orders-manager/operation/orders/cancel") public Object cancel(@RequestBody Map<String,Object> input,HttpServletRequest r){return ok(orders.cancel(Long.parseLong(input.getOrDefault("id",input.get("ordersId")).toString()),CourseIdentity.current(r),Objects.toString(input.get("cancelReason"),"运营取消")));}
    @GetMapping({"/orders-manager/worker/{id}","/orders-manager/agency/{id}"}) public Object providerDetail(@PathVariable Long id,HttpServletRequest r){return ok(orders.detail(id,CourseIdentity.current(r)));}
    @PostMapping({"/orders-manager/worker/start","/orders-manager/agency/start","/orders-manager/worker/finish","/orders-manager/agency/finish"}) public Object advance(@RequestBody Map<String,Object> body,HttpServletRequest r){return ok(orders.advance(Long.parseLong(body.getOrDefault("id",body.get("ordersId")).toString()),CourseIdentity.current(r),r.getRequestURI().endsWith("start")?"start":"finish"));}
}
