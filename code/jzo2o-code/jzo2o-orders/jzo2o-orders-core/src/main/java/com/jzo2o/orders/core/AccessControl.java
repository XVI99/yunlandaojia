package com.jzo2o.orders.core;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import javax.servlet.*;
import javax.servlet.http.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** Local integration credentials are distinct for business, read-only diagnosis and operations. */
@Component
public class AccessControl extends OncePerRequestFilter {
    private final String client, admin, diagnostic;
    private final CourseIdentity identities;
    AccessControl(@Value("${app.client-key}") String client, @Value("${app.admin-key}") String admin,
                  @Value("${app.diagnostic-key}") String diagnostic,CourseIdentity identities) {
        if (client.length()<24 || admin.length()<24 || diagnostic.length()<24
                || client.equals(admin) || admin.equals(diagnostic) || client.equals(diagnostic))
            throw new IllegalArgumentException("Configure three distinct credentials of at least 24 characters");
        this.client=client; this.admin=admin; this.diagnostic=diagnostic;
        this.identities=identities;
    }
    private boolean matches(String token,String key) {
        return MessageDigest.isEqual(token.getBytes(StandardCharsets.UTF_8), ("Bearer "+key).getBytes(StandardCharsets.UTF_8));
    }
    @Override protected void doFilterInternal(HttpServletRequest req,HttpServletResponse res,FilterChain chain)
            throws ServletException, IOException {
        String path=req.getRequestURI();
        if (path.equals("/actuator/health")) { chain.doFilter(req,res); return; }
        String token=req.getHeader("Authorization"); if(token==null) token="";
        if(CourseIdentity.path(path)){
            CourseIdentity.Identity identity=identities.verify(token);
            int role=path.contains("/operation/")?4:path.contains("/agency")?3:path.contains("/worker")?2:1;
            if(identity==null||identity.type!=role){res.setStatus(403);res.setContentType("application/json");res.getWriter().write("{\"code\":403,\"msg\":\"forbidden\"}");return;}
            req.setAttribute("courseIdentity",identity);req.setAttribute("actor","course:"+identity.type+":"+identity.id);
            chain.doFilter(req,res);return;
        }
        boolean isAdmin=matches(token,admin), isDiag=matches(token,diagnostic), isClient=matches(token,client);
        boolean read=req.getMethod().equals("GET");
        boolean allowed=isAdmin || (isDiag && read && (path.startsWith("/internal/") || path.equals("/actuator/prometheus")))
                || (isClient && path.startsWith("/api/"));
        if (!allowed) { res.setStatus(403); res.setContentType("application/json");res.getWriter().write("{\"error\":\"forbidden\"}");return; }
        req.setAttribute("actor",isAdmin?"operator":isDiag?"diagnostic":"integration-client");
        chain.doFilter(req,res);
    }
}
