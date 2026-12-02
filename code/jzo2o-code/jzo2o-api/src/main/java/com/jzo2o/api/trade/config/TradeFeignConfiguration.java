package com.jzo2o.api.trade.config;

import feign.RequestInterceptor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;

/** Applied only to trading clients; never forwards the service credential to other hosts. */
public class TradeFeignConfiguration {
    @Bean
    public RequestInterceptor tradeServiceCredential(@Value("${TRADE_INTERNAL_KEY:${trade.internal-key:}}") String key) {
        return request -> {
            if (!key.isBlank()) request.header("X-Trade-Key", key);
        };
    }
}
