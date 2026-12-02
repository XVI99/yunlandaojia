package com.jzo2o.market.config;

import com.jzo2o.common.constants.HeaderConstants;
import com.jzo2o.common.model.CurrentUserInfo;
import com.jzo2o.common.utils.JwtTool;
import com.jzo2o.mvc.utils.UserContext;
import java.io.IOException;
import javax.servlet.*;
import javax.servlet.http.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** Verify the signed token even when the local port is called without the gateway. */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class OperationAuthenticationFilter extends OncePerRequestFilter {
    private final JwtTool tokens,customerTokens;
    public OperationAuthenticationFilter(@Value("${market.operation-jwt-key}") String key,@Value("${market.customer-jwt-key}")String customerKey) {
        if (key.isBlank()) throw new IllegalArgumentException("运营端签名密钥不能为空");
        tokens = new JwtTool(key);
        customerTokens = new JwtTool(customerKey);
    }
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !request.getServletPath().startsWith("/operation/")&&!request.getServletPath().startsWith("/consumer/");
    }
    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        String token = request.getHeader("Authorization");
        if (token != null && token.startsWith("Bearer ")) token=token.substring(7);
        CurrentUserInfo user = null;
        try {
            if (token != null && token.length() < 8192) {
                cn.hutool.jwt.JWT jwt=cn.hutool.jwt.JWT.of(token);
                long now=System.currentTimeMillis()/1000;
                Object exp=jwt.getPayload("exp"), nbf=jwt.getPayload("nbf");
                if ("HS256".equals(jwt.getHeader("alg")) && exp != null
                        && Long.parseLong(exp.toString()) > now
                        && (nbf == null || Long.parseLong(nbf.toString()) <= now)) {
                    user=(request.getServletPath().startsWith("/operation/")?tokens:customerTokens).parseToken(token);
                }
            }
        } catch (RuntimeException invalid) { user=null; }
        if (user == null || user.getId() == null || user.getId() <= 0
                || !Integer.valueOf(request.getServletPath().startsWith("/operation/")?4:1).equals(user.getUserType())) {
            response.setStatus(403);
            response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write("{\"code\":403,\"msg\":\"需要有效的运营登录身份\"}");
            return;
        }
        UserContext.set(user);
        try {
            // Ignore caller-supplied gateway identity headers; the token is authoritative.
            chain.doFilter(new HttpServletRequestWrapper(request) {
                @Override public String getHeader(String name) {
                    if (HeaderConstants.USER_INFO.equalsIgnoreCase(name)) return null;
                    return super.getHeader(name);
                }
            },response);
        } finally { UserContext.clear(); }
    }
}
