package com.jzo2o.trade.handler.alipay;

import com.alipay.easysdk.payment.common.models.AlipayTradeQueryResponse;
import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.trade.enums.TradingStateEnum;
import com.jzo2o.trade.model.domain.Trading;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class AliQueryResultTest {
    private final Trading trading = trading();

    private static Trading trading() {
        Trading trading = new Trading();
        trading.setTradingOrderNo(1001L);
        trading.setTradingAmount(new BigDecimal("0.01"));
        trading.setTradingState(TradingStateEnum.FKZ);
        return trading;
    }

    private AliBasicPayHandler handler(AlipayTradeQueryResponse response) {
        return new AliBasicPayHandler() {
            @Override protected AlipayTradeQueryResponse requestQuery(Trading ignored) { return response; }
        };
    }

    private AlipayTradeQueryResponse response(String status) {
        return new AlipayTradeQueryResponse().setCode("10000").setOutTradeNo("1001")
                .setTotalAmount("0.01").setTradeNo("provider-1001").setTradeStatus(status);
    }

    @Test void unscannedQrRemainsUnpaid() {
        AlipayTradeQueryResponse missing = new AlipayTradeQueryResponse()
                .setCode("40004").setSubCode("ACQ.TRADE_NOT_EXIST");
        assertFalse(handler(missing).queryTrading(trading));
        assertEquals(TradingStateEnum.FKZ, trading.getTradingState());
        assertNull(trading.getTransactionId());
        assertFalse(handler(response("WAIT_BUYER_PAY")).queryTrading(trading));
        assertEquals(TradingStateEnum.FKZ, trading.getTradingState());
    }

    @Test void gatewayFailureIsNotTreatedAsPendingOrPaid() {
        AlipayTradeQueryResponse failure = new AlipayTradeQueryResponse()
                .setCode("20000").setSubCode("aop.ACQ.SYSTEM_ERROR");
        assertThrows(CommonException.class, () -> handler(failure).queryTrading(trading));
        assertEquals(TradingStateEnum.FKZ, trading.getTradingState());
    }

    @Test void rejectsWrongOrderAmountOrMissingPaidTransactionId() {
        AlipayTradeQueryResponse wrongOrder = response("TRADE_SUCCESS").setOutTradeNo("1002");
        AlipayTradeQueryResponse wrongAmount = response("TRADE_SUCCESS").setTotalAmount("0.02");
        AlipayTradeQueryResponse missingId = response("TRADE_SUCCESS").setTradeNo(null);
        for (AlipayTradeQueryResponse invalid : new AlipayTradeQueryResponse[]{wrongOrder, wrongAmount, missingId}) {
            assertThrows(CommonException.class, () -> handler(invalid).queryTrading(trading));
            assertEquals(TradingStateEnum.FKZ, trading.getTradingState());
            assertNull(trading.getTransactionId());
        }
    }

    @Test void acceptsVerifiedPaidOrClosedResult() {
        assertTrue(handler(response("TRADE_SUCCESS")).queryTrading(trading));
        assertEquals(TradingStateEnum.YJS, trading.getTradingState());
        assertEquals("provider-1001", trading.getTransactionId());
        Trading closed = trading();
        assertTrue(handler(response("TRADE_CLOSED")).queryTrading(closed));
        assertEquals(TradingStateEnum.QXDD, closed.getTradingState());
    }
}
