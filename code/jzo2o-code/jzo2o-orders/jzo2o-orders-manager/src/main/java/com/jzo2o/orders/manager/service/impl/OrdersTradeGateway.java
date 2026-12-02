package com.jzo2o.orders.manager.service.impl;

import com.jzo2o.orders.base.model.domain.Orders;
import java.time.Duration;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.http.*;
import org.springframework.stereotype.Service;
import org.springframework.web.client.*;
import org.springframework.web.server.ResponseStatusException;

/** Course trade module; numeric order ID is sent directly as productOrderNo. */
@Service
public class OrdersTradeGateway {
    private final RestTemplate http;private final String base,key;private final long enterprise;
    OrdersTradeGateway(RestTemplateBuilder builder,@Value("${app.trade-url}")String base,@Value("${app.trade-key}")String key,@Value("${app.trade-enterprise-id:0}")long enterprise){this.http=builder.setConnectTimeout(Duration.ofSeconds(3)).setReadTimeout(Duration.ofSeconds(12)).build();this.base=base;this.key=key;this.enterprise=enterprise;}
    @SuppressWarnings("unchecked") Map<String,Object> call(HttpMethod method,String path,Object body){
        HttpHeaders headers=new HttpHeaders();headers.set("X-Trade-Key",key);headers.setContentType(MediaType.APPLICATION_JSON);
        try{return http.exchange(base+path,method,new HttpEntity<>(body,headers),Map.class).getBody();}
        catch(HttpStatusCodeException e){throw new ResponseStatusException(e.getRawStatusCode()==404?HttpStatus.NOT_FOUND:HttpStatus.SERVICE_UNAVAILABLE,"支付通道暂不可用，请检查商户配置或稍后重试");}
        catch(RestClientException e){throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"支付服务暂不可用");}
    }
    Map<String,Object> create(Orders order,String channel){
        if(enterprise<=0)throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"支付商户尚未配置");
        return call(HttpMethod.POST,"/trade/inner/native",Map.of("enterpriseId",enterprise,"productAppId","jzo2o.orders","productOrderNo",order.getId(),"tradingChannel",channel,"tradingAmount",order.getRealPayAmount(),"memo","家政服务预约","changeChannel",false));
    }
    Map<String,Object> result(long trading){return call(HttpMethod.GET,"/trade/inner/tradings/findTradResultByTradingOrderNo?tradingOrderNo="+trading,null);}
    Map<String,Object> close(long trading){return call(HttpMethod.POST,"/trade/inner/tradings/"+trading+"/close",Map.of());}
    Map<String,Object> refund(long trading,java.math.BigDecimal amount){return call(HttpMethod.POST,"/trade/inner/refund-record/refund?tradingOrderNo="+trading+"&refundAmount="+amount,null);}
}
