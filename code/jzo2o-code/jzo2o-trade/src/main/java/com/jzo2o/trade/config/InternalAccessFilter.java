package com.jzo2o.trade.config;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import javax.servlet.FilterChain;
import javax.servlet.ServletException;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** Protect internal payment APIs independently of the browser's login token. */
@Component
public class InternalAccessFilter extends OncePerRequestFilter {
    private final String key;
    private final boolean enabled;
    private final boolean callbacksEnabled;

    public InternalAccessFilter(@Value("${trade.internal-key:}") String key,
                                @Value("${trade.payments-enabled:false}") boolean enabled,
                                @Value("${trade.callbacks-enabled:${trade.payments-enabled:false}}") boolean callbacksEnabled) {
        this.key = key;
        this.enabled = enabled;
        this.callbacksEnabled = callbacksEnabled;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if (path.startsWith("/inner/")) {
            String supplied = request.getHeader("X-Trade-Key");
            if (key.isBlank() || supplied == null || !MessageDigest.isEqual(
                    key.getBytes(StandardCharsets.UTF_8), supplied.getBytes(StandardCharsets.UTF_8))) {
                reject(response, 403, "支付服务内部凭证无效");
                return;
            }
            if (!enabled && !path.equals("/inner/tradings/findByProductOrder")) {
                reject(response, 503, "支付通道尚未启用，请先配置自己的商户信息");
                return;
            }
        }
        if ((!enabled || !callbacksEnabled) && path.startsWith("/open/")) {
            reject(response, 503, "支付通知尚未启用，请通过查单接口获取结果");
            return;
        }
        chain.doFilter(request, response);
    }

    private static void reject(HttpServletResponse response, int status, String message) throws IOException {
        response.setStatus(status);
        response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write("{\"code\":" + status + ",\"msg\":\"" + message + "\"}");
    }
}
