package com.jzo2o.orders.history.config;

import com.jzo2o.mvc.utils.UserContext;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.*;
import org.springframework.web.servlet.HandlerInterceptor;
import javax.servlet.http.*;

/** Enforce the course endpoint roles after the gateway-provided identity is decoded. */
@Configuration
public class HistoryAccessConfiguration implements WebMvcConfigurer {
    @Override public void addInterceptors(InterceptorRegistry registry){
        registry.addInterceptor(new HandlerInterceptor(){
            @Override public boolean preHandle(HttpServletRequest request,HttpServletResponse response,Object handler)throws Exception{
                String path=request.getRequestURI();int required=path.contains("/operation/")?4:path.contains("/consumer/")?1:path.contains("/worker/")?2:path.contains("/agency/")?3:0;
                if(required!=0&&(UserContext.currentUser()==null||UserContext.currentUser().getUserType()!=required)){
                    response.setStatus(403);response.setContentType("application/json;charset=UTF-8");response.getWriter().write("{\"code\":403,\"msg\":\"无权访问此接口\"}");return false;
                }
                return true;
            }
        }).addPathPatterns("/**").order(100);
    }
}
