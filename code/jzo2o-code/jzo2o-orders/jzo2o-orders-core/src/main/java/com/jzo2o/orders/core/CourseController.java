package com.jzo2o.orders.core;

import java.util.*;
import javax.servlet.http.HttpServletRequest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="app.runtime-role",havingValue="fulfillment",matchIfMissing=true)
@RestController
public class CourseController {
    @org.springframework.beans.factory.annotation.Autowired private ActivityService marketing;
    @org.springframework.beans.factory.annotation.Autowired private CourseCoupons courseCoupons;
    private final BusinessService business;private final DispatchService dispatch;private final JdbcTemplate db;private final OrderService orders;
    CourseController(BusinessService business,DispatchService dispatch,JdbcTemplate db,OrderService orders){this.business=business;this.dispatch=dispatch;this.db=db;this.orders=orders;}
    static Object ok(Object data){return Map.of("code",200,"msg","成功","data",data);}
    @GetMapping({"/orders-seize/worker","/orders-seize/agency","/orders-dispatch/worker/queryForList","/orders-dispatch/agency/queryForPage"})
    public Object pool(HttpServletRequest r){return ok(dispatch.pool(CourseIdentity.current(r),r.getRequestURI().startsWith("/orders-dispatch")));}
    @PostMapping({"/orders-seize/worker","/orders-seize/agency","/orders-dispatch/worker/receive","/orders-dispatch/agency/receive"})
    public Object accept(@RequestBody Map<String,Object> body,HttpServletRequest r){return ok(dispatch.accept(BusinessService.text(body,"id",BusinessService.text(body,"ordersId","")),CourseIdentity.current(r)));}
    @PostMapping({"/orders-dispatch/worker/reject","/orders-dispatch/agency/reject"})
    public Object reject(@RequestBody Map<String,Object> body,HttpServletRequest r){return ok(dispatch.reject(BusinessService.text(body,"id",BusinessService.text(body,"ordersId","")),CourseIdentity.current(r)));}
    @GetMapping({"/orders-dispatch/worker/{id}","/orders-dispatch/agency/{id}"})
    public Object offered(@PathVariable String id,HttpServletRequest r){CourseIdentity.Identity actor=CourseIdentity.current(r);BusinessService.require(db.queryForObject("SELECT COUNT(*) FROM f_dispatch_offers WHERE order_id=? AND provider_id=? AND status='OFFERED'",Integer.class,id,actor.id)==1,"dispatch offer unavailable");return ok(business.view(orders.order(id)));}
    @GetMapping({"/orders-history/operation/orders/page","/orders-history/consumer/orders/list","/orders-history/worker/orders/list","/orders-history/agency/orders/page"})
    public Object history(@RequestParam Map<String,String> query,HttpServletRequest r){return ok(business.page(CourseIdentity.current(r),query,true));}
    @GetMapping({"/orders-history/consumer/orders/{id}","/orders-history/operation/orders/{id}","/orders-history/worker/orders/{id}","/orders-history/agency/orders/{id}"})
    public Object historical(@PathVariable String id,HttpServletRequest r){Object order=business.view(id,CourseIdentity.current(r));return ok(Map.of("orderInfo",order,"ordersInfo",order,"ordersServeInfo",order));}
    @GetMapping({"/market/operation/activity/page","/market/consumer/activity/list"})
    public Object activities(@RequestParam Map<String,String> q,HttpServletRequest r){
        CourseIdentity.Identity actor=CourseIdentity.current(r);
        return ok(r.getRequestURI().contains("/consumer/")?courseCoupons.activities(q):marketing.page(actor,q));
    }
    @PostMapping("/market/operation/activity/save") public Object createActivity(@RequestBody Map<String,Object> input){return ok(marketing.save(input));}
    @GetMapping("/market/operation/activity/{id}") public Object activity(@PathVariable String id){return ok(marketing.detail(id));}
    @PostMapping("/market/operation/activity/revoke/{id}") public Object revoke(@PathVariable String id){return ok(marketing.revoke(id));}
    @PostMapping("/market/consumer/coupon/seize") public Object claim(@RequestBody Map<String,Object> input,HttpServletRequest r){return ok(business.claim(BusinessService.text(input,"activityId",BusinessService.text(input,"id","")),CourseIdentity.current(r)));}
    @GetMapping("/market/consumer/coupon/my") public Object mine(@RequestParam Map<String,String> q,HttpServletRequest r){
        CourseIdentity.Identity actor=CourseIdentity.current(r);
        String last=ActivityService.value(q,"lastId");
        if(!last.isEmpty()&&!CourseCoupons.numeric(last))return ok(marketing.mine(actor,null,q));
        List<Map<String,Object>> list=new ArrayList<>(courseCoupons.mine(actor,null,q));
        if(list.size()<10){
            Map<String,String> legacyQuery=new HashMap<>(q);legacyQuery.remove("lastId");
            list.addAll(marketing.mine(actor,null,legacyQuery));
        }
        return ok(list.subList(0,Math.min(10,list.size())));
    }
    @GetMapping("/market/operation/coupon/page") public Object claims(@RequestParam Map<String,String> q){return ok(marketing.claims(q));}
}
