package com.jzo2o.trade.config;

import com.jzo2o.common.constants.ErrorInfo;
import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.trade.constant.TradingConstant;
import com.jzo2o.trade.model.domain.PayChannel;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** Keep local sandbox requests away from the sample production merchant channels. */
@Component
public class PaymentEnvironmentPolicy {
    public static final String ALIPAY_SANDBOX_HOST = "openapi-sandbox.dl.alipaydev.com";
    private final boolean sandboxOnly;

    public PaymentEnvironmentPolicy(@Value("${trade.sandbox-only:false}") boolean sandboxOnly) {
        this.sandboxOnly = sandboxOnly;
    }

    public void validate(PayChannel channel) {
        if (sandboxOnly && (!TradingConstant.TRADING_CHANNEL_ALI_PAY.equals(channel.getChannelLabel())
                || !ALIPAY_SANDBOX_HOST.equalsIgnoreCase(channel.getDomain()))) {
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED,
                    "当前仅启用支付宝沙箱，请使用已配置的支付宝沙箱通道");
        }
    }
}
