package com.jzo2o.orders.manager.service.impl;

import com.jzo2o.api.market.CouponApi;
import com.jzo2o.api.market.dto.request.*;
import com.jzo2o.api.market.dto.response.*;
import com.jzo2o.common.model.Result;
import io.seata.core.context.RootContext;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

@Service
public class OrdersCouponService {
    private final CouponApi api;private final String key;
    public OrdersCouponService(CouponApi api,@Value("${app.market-key}")String key){this.api=api;this.key=key;}
    private <T>T data(Result<T> result){if(result==null||result.getCode()!=200)throw new ResponseStatusException(HttpStatus.CONFLICT,"优惠券服务拒绝操作");return result.getData();}
    private <T>T invoke(java.util.function.Supplier<Result<T>> call){
        try{return data(call.get());}
        catch(feign.FeignException e){throw new ResponseStatusException(e.status()>=400&&e.status()<500?HttpStatus.CONFLICT:HttpStatus.SERVICE_UNAVAILABLE,"优惠券暂不可用，请刷新后重试");}
    }
    public List<AvailableCouponsResDTO> available(long user,BigDecimal amount){return invoke(()->api.getAvailable(key,user,amount));}
    public BigDecimal use(long user,long order,long coupon,BigDecimal amount){
        CouponUseReqDTO request=new CouponUseReqDTO();request.setId(coupon);request.setOrdersId(Long.toString(order));request.setTotalAmount(amount);
        CouponUseResDTO result=invoke(()->api.use(key,user,RootContext.getXID(),request));return result.getDiscountAmount();
    }
    public void useBack(long user,long order){CouponUseBackReqDTO request=new CouponUseBackReqDTO();request.setUserId(user);request.setOrdersId(Long.toString(order));invoke(()->api.useBack(key,user,RootContext.getXID(),request));}
}
