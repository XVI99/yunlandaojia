package com.jzo2o.orders.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import javax.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class CourseIdentity {
    public static class Identity {
        public final long id; public final int type; public final String name;
        public Identity(long id,int type){this(id,type,type==0?"系统定时任务":(type==4?"运营人员":"用户")+id);}
        public Identity(long id,int type,String name){this.id=id;this.type=type;this.name=name==null||name.isBlank()?"用户"+id:name.substring(0,Math.min(100,name.length()));}
    }
    static String userName(Object value) {
        String text=Objects.toString(value,"");
        try { String decoded=new String(Base64.getDecoder().decode(text),StandardCharsets.UTF_8);
            if(!decoded.isBlank()&&decoded.indexOf('\uFFFD')<0&&decoded.chars().noneMatch(Character::isISOControl))return decoded;
        } catch(IllegalArgumentException ignored) {}
        return text;
    }
    private final ObjectMapper json;private final String customer,operation;
    CourseIdentity(ObjectMapper json,@Value("${app.course-customer-key}")String customer,@Value("${app.course-operation-key}")String operation){this.json=json;this.customer=customer;this.operation=operation;}
    @SuppressWarnings("unchecked")
    Identity verify(String token){
        try{
            if(token.startsWith("Bearer "))token=token.substring(7);
            String[] parts=token.split("\\.");if(parts.length!=3)return null;
            Map<String,Object> header=json.readValue(Base64.getUrlDecoder().decode(parts[0]),Map.class);
            if(!"HS256".equals(header.get("alg")))return null;
            Map<String,Object> payload=json.readValue(Base64.getUrlDecoder().decode(parts[1]),Map.class);
            Map<String,Object> user=(Map<String,Object>)payload.get("user");
            int type=((Number)user.get("userType")).intValue();long id=Long.parseLong(user.get("id").toString());
            if(type<1||type>4||id<=0)return null;
            String key=type==4?operation:customer;if(key.isBlank())return null;
            Mac mac=Mac.getInstance("HmacSHA256");mac.init(new SecretKeySpec(key.getBytes(StandardCharsets.UTF_8),"HmacSHA256"));
            if(!MessageDigest.isEqual(mac.doFinal((parts[0]+"."+parts[1]).getBytes(StandardCharsets.UTF_8)),Base64.getUrlDecoder().decode(parts[2])))return null;
            long now=System.currentTimeMillis()/1000;
            if(!(payload.get("exp") instanceof Number)||((Number)payload.get("exp")).longValue()<=now)return null;
            if(payload.get("nbf") instanceof Number&&((Number)payload.get("nbf")).longValue()>now)return null;
            return new Identity(id,type,userName(user.get("name")));
        }catch(Exception invalid){return null;}
    }
    static boolean path(String path){return path.startsWith("/orders-manager/")||path.startsWith("/orders-history/")||path.startsWith("/orders-seize/")||path.startsWith("/orders-dispatch/")||path.startsWith("/market/")||path.startsWith("/trade/")||path.startsWith("/foundations/customer/serve/search");}
    public static Identity current(HttpServletRequest request){Identity i=(Identity)request.getAttribute("courseIdentity");if(i==null)throw OrderService.reject(org.springframework.http.HttpStatus.FORBIDDEN,"authenticated user required");return i;}
}
