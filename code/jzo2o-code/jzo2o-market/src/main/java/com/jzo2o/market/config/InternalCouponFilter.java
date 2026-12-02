package com.jzo2o.market.config;

import com.jzo2o.common.model.CurrentUserInfo;
import com.jzo2o.mvc.utils.UserContext;
import io.seata.core.context.RootContext;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import javax.servlet.*;
import javax.servlet.http.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

@Component
@Order(Ordered.HIGHEST_PRECEDENCE+9)
public class InternalCouponFilter extends OncePerRequestFilter {
    private final byte[] key;
    public InternalCouponFilter(@Value("${MARKET_INTERNAL_KEY:}") String key){this.key=key.getBytes(StandardCharsets.UTF_8);}
    @Override protected boolean shouldNotFilter(HttpServletRequest r){return !r.getServletPath().startsWith("/inner/");}
    @Override protected void doFilterInternal(HttpServletRequest request,HttpServletResponse response,FilterChain chain)
            throws java.io.IOException,ServletException {
        String supplied=request.getHeader("X-Market-Key"),delegated=request.getHeader("X-Market-User");long user=0;
        try{user=Long.parseLong(delegated);}catch(Exception ignored){}
        if(key.length<24||supplied==null||!MessageDigest.isEqual(key,supplied.getBytes(StandardCharsets.UTF_8))||user<=0){
            response.setStatus(403);response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write("{\"code\":403,\"msg\":\"需要内部服务凭证及用户身份\"}");return;
        }
        String previous=RootContext.getXID(),xid=request.getHeader(RootContext.KEY_XID);
        if(xid!=null&&(xid.length()>200||!xid.matches("[a-zA-Z0-9_.:/-]+"))){response.sendError(400);return;}
        CurrentUserInfo identity=new CurrentUserInfo(user,null,null,1);UserContext.set(identity);
        if(xid!=null)RootContext.bind(xid);
        try{chain.doFilter(new HttpServletRequestWrapper(request){
            @Override public String getHeader(String name){
                if(com.jzo2o.common.constants.HeaderConstants.USER_INFO.equalsIgnoreCase(name))return null;
                return super.getHeader(name);
            }
        },response);}
        finally{UserContext.clear();RootContext.unbind();if(previous!=null)RootContext.bind(previous);}
    }
}
