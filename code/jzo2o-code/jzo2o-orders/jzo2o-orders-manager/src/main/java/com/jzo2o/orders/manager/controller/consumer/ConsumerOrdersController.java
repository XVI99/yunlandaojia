package com.jzo2o.orders.manager.controller.consumer;
import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.model.dto.request.PlaceOrderReqDTO;
import com.jzo2o.orders.manager.service.IOrdersCreateService;
import com.jzo2o.orders.manager.service.IOrdersManagerService;
import com.jzo2o.orders.manager.service.impl.OrdersLifecycleService;
import java.util.*;
import javax.servlet.http.HttpServletRequest;
import javax.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController("consumerOrdersController")
public class ConsumerOrdersController {
    private final IOrdersCreateService creation;private final IOrdersManagerService orders;private final OrdersLifecycleService lifecycle;
    public ConsumerOrdersController(IOrdersCreateService creation,IOrdersManagerService orders,OrdersLifecycleService lifecycle){this.creation=creation;this.orders=orders;this.lifecycle=lifecycle;}
    static Object ok(Object value){return Map.of("code",200,"msg","成功","data",value);}
    @PostMapping("/orders-manager/consumer/orders/place")
    public Object place(@Valid @RequestBody PlaceOrderReqDTO body,@RequestHeader(value="Idempotency-Key",required=false)String key,HttpServletRequest r){return ok(creation.placeOrder(body,CourseIdentity.current(r),key));}
    @GetMapping("/orders-manager/consumer/orders/getAvailableCoupons")
    public Object usable(@RequestParam Long serveId,@RequestParam(required=false)Integer purNum,HttpServletRequest r){return ok(creation.getAvailableCoupons(serveId,purNum,CourseIdentity.current(r)));}
    @GetMapping({"/orders-manager/consumer/orders/consumerQueryList","/orders-manager/consumer/orders/page"})
    public Object page(@RequestParam(required=false)Integer ordersStatus,@RequestParam(required=false)Long sortBy,HttpServletRequest r){return ok(orders.consumerQueryList(CourseIdentity.current(r).id,ordersStatus,sortBy));}
    @GetMapping("/orders-manager/consumer/orders/{id}")
    public Object detail(@PathVariable Long id,HttpServletRequest r){return ok(lifecycle.detail(id,CourseIdentity.current(r)));}
    @PutMapping("/orders-manager/consumer/orders/pay/{id}")
    public Object pay(@PathVariable Long id,@RequestBody(required=false)Map<String,Object> input,HttpServletRequest r){return ok(lifecycle.pay(id,input==null?"WECHAT_PAY":Objects.toString(input.get("tradingChannel"),"WECHAT_PAY"),CourseIdentity.current(r)));}
    @GetMapping("/orders-manager/consumer/orders/pay/{id}/result")
    public Object payResult(@PathVariable Long id,HttpServletRequest r){return ok(lifecycle.getPayResultFromTradServer(id,CourseIdentity.current(r)));}
    @PutMapping("/orders-manager/consumer/orders/cancel")
    public Object cancel(@RequestBody Map<String,Object> input,HttpServletRequest r){return ok(lifecycle.cancel(Long.parseLong(input.getOrDefault("id",input.get("ordersId")).toString()),CourseIdentity.current(r),Objects.toString(input.get("cancelReason"),"用户取消")));}
    @PutMapping("/orders-manager/consumer/orders/hide/{id}")
    public Object hide(@PathVariable Long id,HttpServletRequest r){return ok(lifecycle.hide(id,CourseIdentity.current(r)));}
}
