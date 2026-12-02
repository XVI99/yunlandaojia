package com.jzo2o.orders.core;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.*;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestTemplate;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

class TradeClientTest {
    private static final String PAYMENT="00000000-0000-0000-0000-000000000001";
    private static final String ORDER="00000000-0000-0000-0000-000000000002";
    private final Map<String,Object> payment=Map.of("id",PAYMENT,"order_id",ORDER,"amount_cents",8000L);
    private JdbcTemplate db;private TradeClient client;private MockRestServiceServer server;
    @BeforeEach void setup(){
        RestTemplate http=new RestTemplate();server=MockRestServiceServer.bindTo(http).build();
        RestTemplateBuilder builder=mock(RestTemplateBuilder.class);
        when(builder.setConnectTimeout(any(Duration.class))).thenReturn(builder);
        when(builder.setReadTimeout(any(Duration.class))).thenReturn(builder);when(builder.build()).thenReturn(http);
        db=mock(JdbcTemplate.class);
        when(db.queryForList("SELECT product_order_no FROM f_trade_bindings WHERE payment_id=?",Long.class,PAYMENT)).thenReturn(List.of(123L));
        when(db.queryForMap("SELECT * FROM f_payments WHERE id=?",PAYMENT)).thenReturn(payment);
        client=new TradeClient(builder,"http://trade","server-key",99L,db);
    }
    String remote(String amount){return "{\"productOrderNo\":123,\"tradingOrderNo\":9007199254740993,\"tradingAmount\":"+amount+",\"tradingChannel\":\"WECHAT_PAY\",\"tradingState\":2}";}
    void lookup(){server.expect(requestTo("http://trade/trade/inner/tradings/findByProductOrder?productAppId=jzo2o.fulfillment&productOrderNo=123"))
        .andRespond(withSuccess(remote("80.00"),MediaType.APPLICATION_JSON));}
    @Test void createUsesNumericBusinessKeyAndServerAmount(){
        server.expect(requestTo("http://trade/trade/inner/native")).andExpect(method(HttpMethod.POST))
            .andExpect(header("X-Trade-Key","server-key")).andExpect(content().json("{\"enterpriseId\":99,\"productOrderNo\":123,\"tradingAmount\":80.00}"))
            .andRespond(withSuccess(remote("80.00"),MediaType.APPLICATION_JSON));
        Map<String,Object> result=client.create(payment,"WECHAT_PAY");
        assertEquals(PAYMENT,result.get("tradingOrderNo"));assertEquals(ORDER,result.get("productOrderNo"));
        assertEquals("9007199254740993",result.get("providerTradingOrderNo"));assertEquals("COURSE",result.get("mode"));server.verify();
    }
    @Test void mismatchedAmountCannotAdvanceAnOrder(){
        server.expect(anything()).andRespond(withSuccess(remote("0.01"),MediaType.APPLICATION_JSON));
        assertThrows(ResponseStatusException.class,()->client.create(payment,"WECHAT_PAY"));server.verify();
    }
    @Test void queryResolvesCreateResponseLostBeforeLocalCommit(){
        lookup();server.expect(requestTo("http://trade/trade/inner/tradings/findTradResultByTradingOrderNo?tradingOrderNo=9007199254740993"))
            .andRespond(withSuccess(remote("80.00"),MediaType.APPLICATION_JSON));
        assertEquals(PAYMENT,client.query(PAYMENT).get("tradingOrderNo"));server.verify();
    }
    @Test void emptyLookupIsNotTreatedAsPaymentSuccess(){
        server.expect(anything()).andRespond(withSuccess("",MediaType.APPLICATION_JSON));
        assertEquals(HttpStatus.NOT_FOUND,assertThrows(ResponseStatusException.class,()->client.query(PAYMENT)).getStatus());server.verify();
    }
    @Test void refundUsesSuppliedFormContractAndKeepsPendingStatus(){
        lookup();server.expect(requestTo("http://trade/trade/inner/refund-record/refund?tradingOrderNo=9007199254740993&refundAmount=80.00"))
            .andExpect(method(HttpMethod.POST)).andRespond(withSuccess("{\"refundNo\":111,\"refundStatus\":0}",MediaType.APPLICATION_JSON));
        Map<String,Object> result=client.refund(Map.of("payment_id",PAYMENT,"amount_cents",8000L));
        assertEquals(1,result.get("refundStatus"));server.verify();
    }
    @Test void historicalSimulationIsNeverConvertedToRealTrading(){
        when(db.queryForList("SELECT product_order_no FROM f_trade_bindings WHERE payment_id=?",Long.class,PAYMENT)).thenReturn(List.of());
        assertThrows(ResponseStatusException.class,()->client.query(PAYMENT));server.verify();
    }
}
