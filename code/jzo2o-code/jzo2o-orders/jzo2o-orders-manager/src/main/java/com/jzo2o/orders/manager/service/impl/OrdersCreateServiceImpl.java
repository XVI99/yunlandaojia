package com.jzo2o.orders.manager.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.jzo2o.orders.base.config.OrderStateMachine;
import com.jzo2o.orders.base.mapper.OrdersMapper;
import com.jzo2o.orders.base.model.domain.Orders;
import com.jzo2o.orders.base.model.dto.OrderSnapshotDTO;
import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.model.dto.request.PlaceOrderReqDTO;
import com.jzo2o.orders.manager.model.dto.response.PlaceOrderResDTO;
import com.jzo2o.orders.manager.service.IOrdersCreateService;
import io.seata.spring.annotation.GlobalTransactional;
import com.jzo2o.redis.annotations.Lock;
import java.math.BigDecimal;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;
import org.redisson.api.*;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** Course order creation: numeric order, coupon write-off, state initialization in one global transaction. */
@Service
public class OrdersCreateServiceImpl extends ServiceImpl<OrdersMapper,Orders> implements IOrdersCreateService {
    private final JdbcTemplate db,catalog;
    private final OrderStateMachine machine;
    private final OrdersCouponService coupons;
    private final StringRedisTemplate redis;
    private final RedissonClient locks;
    private final ObjectProvider<OrdersCreateServiceImpl> self;
    public OrdersCreateServiceImpl(JdbcTemplate db,@Qualifier("catalogJdbc")JdbcTemplate catalog,OrderStateMachine machine,
            OrdersCouponService coupons,StringRedisTemplate redis,RedissonClient locks,ObjectProvider<OrdersCreateServiceImpl> self){
        this.db=db;this.catalog=catalog;this.machine=machine;this.coupons=coupons;this.redis=redis;this.locks=locks;this.self=self;
    }
    static ResponseStatusException reject(HttpStatus status,String reason){return new ResponseStatusException(status,reason);}
    Map<String,Object> price(long serve){
        List<Map<String,Object>> rows=catalog.queryForList("SELECT s.id,s.city_code,s.price,i.id AS serve_item_id,i.name AS serve_item_name,i.img AS serve_item_img,i.unit,t.id AS serve_type_id,t.name AS serve_type_name FROM serve s JOIN serve_item i ON i.id=s.serve_item_id JOIN serve_type t ON t.id=i.serve_type_id JOIN region r ON r.id=s.region_id WHERE s.id=? AND s.sale_status=2 AND i.active_status=2 AND t.active_status=2 AND r.active_status=2",serve);
        if(rows.isEmpty())throw reject(HttpStatus.NOT_FOUND,"服务未上架或区域未启用");return rows.get(0);
    }
    @Override public PlaceOrderResDTO placeOrder(PlaceOrderReqDTO input,CourseIdentity.Identity actor,String requestKey){
        if(actor.type!=1)throw reject(HttpStatus.FORBIDDEN,"只有用户可以预约下单");
        int quantity=input.getPurNum()==null?1:input.getPurNum();
        if(input.getServeId()==null||input.getAddressBookId()==null||input.getServeStartTime()==null||quantity<1||quantity>99)
            throw reject(HttpStatus.BAD_REQUEST,"请填写服务、地址、预约时间及正确的购买数量");
        if(!input.getServeStartTime().isAfter(LocalDateTime.now()))throw reject(HttpStatus.BAD_REQUEST,"预约时间必须晚于当前时间");
        String fingerprint=cn.hutool.crypto.SecureUtil.sha256(actor.id+"|"+input.getServeId()+"|"+input.getAddressBookId()+"|"+input.getServeStartTime()+"|"+quantity+"|"+input.getCouponId());
        String key=requestKey==null||requestKey.isBlank()?fingerprint:requestKey;
        if(key.length()>80)throw reject(HttpStatus.BAD_REQUEST,"请求键最长80个字符");
        PlaceOrderResDTO previous=previous(actor.id,key,fingerprint);
        if(previous!=null)return previous;
        return self.getObject().placeOrderLocked(input,actor,key,fingerprint,quantity);
    }
    private PlaceOrderResDTO previous(long userId,String key,String fingerprint){
        List<Map<String,Object>> rows=db.queryForList("SELECT id,fingerprint FROM orders_submission WHERE user_id=? AND request_key=?",userId,key);
        if(rows.isEmpty())return null;
        if(!fingerprint.equals(rows.get(0).get("fingerprint")))throw reject(HttpStatus.CONFLICT,"请求键不能用于不同订单");
        return new PlaceOrderResDTO(rows.get(0).get("id").toString());
    }
    @Lock(formatter="ORDERS:CREATE:LOCK:#{actor.id}:#{input.serveId}",time=30,waitTime=1,unlock=false)
    public PlaceOrderResDTO placeOrderLocked(PlaceOrderReqDTO input,CourseIdentity.Identity actor,String key,String fingerprint,int quantity){
            PlaceOrderResDTO previous=previous(actor.id,key,fingerprint);
            if(previous!=null)return previous;
            Map<String,Object> service=price(input.getServeId());
            List<Map<String,Object>> addresses=catalog.queryForList("SELECT * FROM `jzo2o-customer`.address_book WHERE id=? AND user_id=? AND is_deleted=0",input.getAddressBookId(),actor.id);
            if(addresses.isEmpty())throw reject(HttpStatus.CONFLICT,"地址不属于当前用户或已删除");
            Map<String,Object> address=addresses.get(0);
            if(address.get("lon")==null||address.get("lat")==null)throw reject(HttpStatus.CONFLICT,"地址缺少定位信息");
            long id=nextOrderId();
            Orders order=new Orders().setId(id).setUserId(actor.id).setServeId(input.getServeId())
                .setServeTypeId(((Number)service.get("serve_type_id")).longValue()).setServeTypeName((String)service.get("serve_type_name"))
                .setServeItemId(((Number)service.get("serve_item_id")).longValue()).setServeItemName((String)service.get("serve_item_name"))
                .setServeItemImg((String)service.get("serve_item_img")).setUnit(((Number)service.get("unit")).intValue())
                .setPrice((BigDecimal)service.get("price")).setPurNum(quantity).setCityCode((String)service.get("city_code"))
                .setServeStartTime(input.getServeStartTime()).setContactsName((String)address.get("name")).setContactsPhone((String)address.get("phone"))
                .setServeAddress(Objects.toString(address.get("province"),"")+Objects.toString(address.get("city"),"")+Objects.toString(address.get("county"),"")+address.get("address"))
                .setLon(((Number)address.get("lon")).doubleValue()).setLat(((Number)address.get("lat")).doubleValue())
                .setOrdersStatus(0).setPayStatus(2).setRefundStatus(0).setDisplay(1).setDiscountAmount(BigDecimal.ZERO)
                .setCreateTime(LocalDateTime.now()).setUpdateTime(LocalDateTime.now());
            order.setTotalAmount(order.getPrice().multiply(BigDecimal.valueOf(quantity))).setRealPayAmount(order.getPrice().multiply(BigDecimal.valueOf(quantity)));
            order.setSortBy(order.getServeStartTime().atZone(ZoneId.of("Asia/Shanghai")).toEpochSecond()*1000000L+id%1000000L);
            Long coupon=input.getCouponId()==null||input.getCouponId().isBlank()?null:Long.valueOf(input.getCouponId());
            // Obtain the Spring proxy so @Transactional / @GlobalTransactional intercept these calls.
            if(coupon==null)self.getObject().saveOrders(order,key,fingerprint);else self.getObject().saveOrdersWithCoupon(order,coupon,key,fingerprint);
            return new PlaceOrderResDTO(Long.toString(id));
    }
    long nextOrderId(){
        String day=LocalDate.now().format(DateTimeFormatter.ofPattern("yyMMdd"));String key="ORDERS:ID:"+day;
        if(Boolean.FALSE.equals(redis.hasKey(key))){Long max=db.queryForObject("SELECT MAX(id) FROM orders WHERE id>=? AND id<?",Long.class,Long.parseLong(day+"0000000000000"),Long.parseLong(day+"0000000000000")+10000000000000L);redis.opsForValue().setIfAbsent(key,Long.toString(max==null?0:max%10000000000000L));}
        Long number=redis.opsForValue().increment(key);
        if(number==null||number>=45000000L)throw reject(HttpStatus.SERVICE_UNAVAILABLE,"当前订单分表容量已满，需要扩展物理表");
        return Long.parseLong(day+String.format("%013d",number));
    }
    @GlobalTransactional @Transactional public void saveOrders(Orders order,String key,String fingerprint){save(order);saveSubmission(order,null,key,fingerprint);machine.start(order.getUserId(),order.getId().toString(),BeanUtil.toBean(order,OrderSnapshotDTO.class));}
    @GlobalTransactional @Transactional public void saveOrdersWithCoupon(Orders order,Long coupon,String key,String fingerprint){
        BigDecimal discount=coupons.use(order.getUserId(),order.getId(),coupon,order.getTotalAmount());
        order.setDiscountAmount(discount).setRealPayAmount(order.getTotalAmount().subtract(discount));
        save(order);saveSubmission(order,coupon,key,fingerprint);machine.start(order.getUserId(),order.getId().toString(),BeanUtil.toBean(order,OrderSnapshotDTO.class));
    }
    void saveSubmission(Orders order,Long coupon,String key,String fingerprint){db.update("INSERT INTO orders_submission(id,user_id,request_key,fingerprint,coupon_id) VALUES(?,?,?,?,?)",order.getId(),order.getUserId(),key,fingerprint,coupon);}
    @Override public Object getAvailableCoupons(Long serveId,Integer purNum,CourseIdentity.Identity actor){
        int quantity=purNum==null?1:purNum;if(quantity<1||quantity>99)throw reject(HttpStatus.BAD_REQUEST,"购买数量不合法");
        return coupons.available(actor.id,((BigDecimal)price(serveId).get("price")).multiply(BigDecimal.valueOf(quantity)));
    }
}
