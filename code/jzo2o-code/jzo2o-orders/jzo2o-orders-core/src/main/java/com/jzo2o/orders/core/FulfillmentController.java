package com.jzo2o.orders.core;

import java.util.*;
import javax.validation.Valid;
import javax.validation.constraints.Positive;
import org.springframework.web.bind.annotation.*;
import org.springframework.validation.annotation.Validated;

/** Integration endpoints require the client credential; user IDs are trusted test identities, not public authentication. */
@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="app.runtime-role",havingValue="fulfillment",matchIfMissing=true)
@RestController @RequestMapping("/api") @Validated
public class FulfillmentController {
    private final OrderService orders;private final CouponService coupons;
    FulfillmentController(OrderService orders,CouponService coupons){this.orders=orders;this.coupons=coupons;}
    @GetMapping("/catalog") public Object catalog(@RequestParam String city){return orders.catalog(city);}
    @PostMapping("/orders") public Object create(@Valid @RequestBody OrderService.Booking booking){return orders.book(booking);}
    @GetMapping("/orders/{id}") public Object get(@PathVariable String id,@RequestParam @Positive long userId){
        Map<String,Object> row=orders.order(id);if(((Number)row.get("user_id")).longValue()!=userId)throw OrderService.reject(org.springframework.http.HttpStatus.FORBIDDEN,"order belongs to another user");return row;
    }
    @PostMapping("/orders/{id}/{action}") public Object action(@PathVariable String id,@PathVariable String action,@RequestParam @Positive long actorId){return orders.transition(id,action,actorId);}
    @PostMapping("/coupons/{id}/claim") @ResponseStatus(org.springframework.http.HttpStatus.ACCEPTED)
    public Object claim(@PathVariable String id,@RequestParam @Positive long userId){return coupons.claim(id,userId);}
    @GetMapping("/coupons/{id}/receipt") public Object receipt(@PathVariable String id,@RequestParam @Positive long userId){return coupons.receipt(id,userId);}
}
