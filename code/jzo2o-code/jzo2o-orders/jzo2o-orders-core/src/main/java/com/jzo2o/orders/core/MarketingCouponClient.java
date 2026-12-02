package com.jzo2o.orders.core;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.jzo2o.api.market.CouponApi;
import com.jzo2o.api.market.dto.request.*;
import com.jzo2o.api.market.dto.response.*;
import com.jzo2o.common.model.Result;
import feign.FeignException;
import io.seata.core.context.RootContext;
import java.math.BigDecimal;
import java.util.*;
import java.util.function.Supplier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cloud.openfeign.EnableFeignClients;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpStatus;

@Configuration(proxyBeanMethods=false)
@EnableFeignClients(clients=CouponApi.class)
public class MarketingCouponClient {
    private final CouponApi api;
    private final String key;
    private final ObjectMapper json;
    final boolean enabled;
    public MarketingCouponClient(CouponApi api,ObjectMapper json,
            @Value("${MARKET_INTERNAL_KEY:}") String key,@Value("${app.remote-coupons:false}") boolean enabled){
        this.api=api;this.json=json;this.key=key;this.enabled=enabled;
        if(enabled&&key.length()<24)throw new IllegalArgumentException("缺少营销服务内部凭证");
    }
    private <T> T call(Supplier<Result<T>> request){
        try{
            Result<T> result=request.get();
            if(result==null||result.getCode()!=200)throw OrderService.reject(HttpStatus.CONFLICT,"优惠券服务拒绝本次操作");
            return result.getData();
        }catch(FeignException e){
            HttpStatus status=HttpStatus.resolve(e.status());
            throw OrderService.reject(status!=null&&status.is4xxClientError()?status:HttpStatus.SERVICE_UNAVAILABLE,"优惠券服务暂不可用或优惠券状态已变化");
        }
    }
    public List<Map<String,Object>> available(long user,long cents){
        List<AvailableCouponsResDTO> choices=call(()->api.getAvailable(key,user,BigDecimal.valueOf(cents,2)));
        List<Map<String,Object>> result=new ArrayList<>();
        if(choices!=null)for(AvailableCouponsResDTO choice:choices){
            Map<String,Object> row=json.convertValue(choice,new TypeReference<Map<String,Object>>(){});
            row.put("id",choice.getId().toString());row.put("activityId",choice.getActivityId().toString());
            row.put("validityTime",choice.getValidityTime().toString().replace('T',' '));result.add(row);
        }
        return result;
    }
    long use(long coupon,long user,String order,long cents){
        if(!RootContext.inGlobalTransaction())throw new IllegalStateException("跨服务用券必须在全局事务内执行");
        CouponUseReqDTO request=new CouponUseReqDTO();request.setId(coupon);request.setOrdersId(order);request.setTotalAmount(BigDecimal.valueOf(cents,2));
        CouponUseResDTO response=call(()->api.use(key,user,RootContext.getXID(),request));
        long discount=response.getDiscountAmount().movePointRight(2).longValueExact();
        BusinessService.require(discount>0&&discount<cents,"优惠券优惠金额无效");return discount;
    }
    void useBack(long user,String order){
        if(!RootContext.inGlobalTransaction())throw new IllegalStateException("跨服务退券必须在全局事务内执行");
        CouponUseBackReqDTO request=new CouponUseBackReqDTO();request.setOrdersId(order);request.setUserId(user);
        call(()->api.useBack(key,user,RootContext.getXID(),request));
    }
}
