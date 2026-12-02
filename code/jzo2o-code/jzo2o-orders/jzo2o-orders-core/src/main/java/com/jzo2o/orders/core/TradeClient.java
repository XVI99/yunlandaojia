package com.jzo2o.orders.core;

import java.time.Duration;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.http.*;
import org.springframework.stereotype.Component;
import org.springframework.web.client.*;
import org.springframework.jdbc.core.JdbcTemplate;

/** Dedicated server-to-server client; the browser never receives the payment service credential. */
@Component
class TradeClient {
    private static final String APP="jzo2o.fulfillment";
    private final RestTemplate http;private final String base,key;private final long enterpriseId;private final JdbcTemplate db;
    TradeClient(RestTemplateBuilder builder,@Value("${app.trade-url}")String base,@Value("${app.trade-key}")String key,
                @Value("${app.trade-enterprise-id:0}")long enterpriseId,JdbcTemplate db){
        this.base=base;this.key=key;this.enterpriseId=enterpriseId;this.db=db;
        http=builder.setConnectTimeout(Duration.ofSeconds(3)).setReadTimeout(Duration.ofSeconds(12)).build();
    }
    @SuppressWarnings("unchecked")
    Map<String,Object> call(HttpMethod method,String path,Object body){
        HttpHeaders headers=new HttpHeaders();headers.set("X-Trade-Key",key);headers.setContentType(MediaType.APPLICATION_JSON);
        try{return http.exchange(base+path,method,new HttpEntity<>(body,headers),Map.class).getBody();}
        catch(HttpStatusCodeException e){
            if(e.getRawStatusCode()==404)throw OrderService.reject(HttpStatus.NOT_FOUND,"payment provider trade does not yet exist");
            if(e.getRawStatusCode()==409)throw OrderService.reject(HttpStatus.CONFLICT,"交易状态发生变化，请重新查询支付结果");
            throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"支付通道暂不可用，请检查商户配置与支付服务状态");
        }catch(RestClientException e){throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"支付服务暂不可用，请稍后重试");}
    }
    long productNo(Map<String,Object> p){
        List<Long> rows=db.queryForList("SELECT product_order_no FROM f_trade_bindings WHERE payment_id=?",Long.class,p.get("id"));
        if(rows.isEmpty())throw OrderService.reject(HttpStatus.CONFLICT,"历史交易未接入当前支付服务，请勿将其当作真实交易");
        return rows.get(0);
    }
    Map<String,Object> payment(String id){return db.queryForMap("SELECT * FROM f_payments WHERE id=?",UUID.fromString(id).toString());}
    Map<String,Object> lookup(Map<String,Object> p){
        Map<String,Object> remote=call(HttpMethod.GET,"/trade/inner/tradings/findByProductOrder?productAppId="+APP+"&productOrderNo="+productNo(p),null);
        if(remote==null||remote.isEmpty())throw OrderService.reject(HttpStatus.NOT_FOUND,"payment provider trade does not yet exist");
        normalize(p,remote);
        return remote;
    }
    Map<String,Object> normalize(Map<String,Object> p,Map<String,Object> remote){
        BusinessService.require(remote!=null&&BusinessService.number(remote.get("productOrderNo"))==productNo(p),"payment business identifier mismatch");
        BusinessService.require(BusinessService.cents(remote.get("tradingAmount"))==BusinessService.number(p.get("amount_cents")),"payment amount mismatch");
        String tradingNo=Objects.toString(remote.get("tradingOrderNo"),"");
        BusinessService.require(tradingNo.matches("[1-9][0-9]*"),"payment transaction identifier missing");
        Map<String,Object> result=new LinkedHashMap<>(remote);
        result.put("providerTradingOrderNo",tradingNo);
        result.put("productOrderNo",p.get("order_id"));result.put("tradingOrderNo",p.get("id"));result.put("mode","COURSE");
        result.putIfAbsent("tradingState",2);return result;
    }
    Map<String,Object> create(Map<String,Object> p,String channel){
        if(enterpriseId<=0)throw OrderService.reject(HttpStatus.SERVICE_UNAVAILABLE,"支付商户尚未配置，请配置自己的商户信息");
        Map<String,Object> remote=call(HttpMethod.POST,"/trade/inner/native",Map.of(
                "enterpriseId",enterpriseId,"productAppId",APP,"productOrderNo",productNo(p),
                "tradingChannel",channel,"tradingAmount",BusinessService.money(p.get("amount_cents")),
                "memo","家政服务预约","changeChannel",false));
        return normalize(p,remote);
    }
    Map<String,Object> query(String id){
        Map<String,Object> p=payment(id),found=lookup(p);
        return normalize(p,call(HttpMethod.GET,"/trade/inner/tradings/findTradResultByTradingOrderNo?tradingOrderNo="+found.get("tradingOrderNo"),null));
    }
    Map<String,Object> close(String id){
        Map<String,Object> p=payment(id),found=lookup(p);
        return normalize(p,call(HttpMethod.POST,"/trade/inner/tradings/"+found.get("tradingOrderNo")+"/close",Map.of()));
    }
    Map<String,Object> refund(Map<String,Object> r){
        Map<String,Object> p=payment(r.get("payment_id").toString()),found=lookup(p);
        Map<String,Object> result=call(HttpMethod.POST,"/trade/inner/refund-record/refund?tradingOrderNo="+
                found.get("tradingOrderNo")+"&refundAmount="+BusinessService.money(r.get("amount_cents")),null);
        BusinessService.require(result!=null&&result.get("refundStatus") instanceof Number,"refund response missing");
        if(((Number)result.get("refundStatus")).intValue()==0)result.put("refundStatus",1);
        return result;
    }
}
