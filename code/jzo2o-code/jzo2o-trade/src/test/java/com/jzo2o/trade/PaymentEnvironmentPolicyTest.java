package com.jzo2o.trade;

import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.trade.config.PaymentEnvironmentPolicy;
import com.jzo2o.trade.model.domain.PayChannel;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PaymentEnvironmentPolicyTest {
    private PayChannel channel(String label, String host) {
        PayChannel channel = new PayChannel();
        channel.setChannelLabel(label);
        channel.setDomain(host);
        return channel;
    }

    @Test void sandboxRejectsProductionAndOtherPaymentChannels() {
        PaymentEnvironmentPolicy policy = new PaymentEnvironmentPolicy(true);
        assertThrows(CommonException.class, () -> policy.validate(channel("ALI_PAY", "openapi.alipay.com")));
        assertThrows(CommonException.class, () -> policy.validate(channel("WECHAT_PAY", "api.mch.weixin.qq.com")));
        assertThrows(CommonException.class, () -> policy.validate(channel("ALI_PAY",
                PaymentEnvironmentPolicy.ALIPAY_SANDBOX_HOST + ".example.com")));
        assertDoesNotThrow(() -> policy.validate(channel("ALI_PAY", PaymentEnvironmentPolicy.ALIPAY_SANDBOX_HOST)));
    }
}
