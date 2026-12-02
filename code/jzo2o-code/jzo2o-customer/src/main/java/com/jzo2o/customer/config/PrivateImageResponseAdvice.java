package com.jzo2o.customer.config;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.jzo2o.api.publics.StorageApi;
import org.springframework.core.MethodParameter;
import org.springframework.http.MediaType;
import org.springframework.http.converter.HttpMessageConverter;
import org.springframework.http.server.*;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.servlet.mvc.method.annotation.ResponseBodyAdvice;
import javax.annotation.Resource;
import java.util.*;
@RestControllerAdvice(basePackages="com.jzo2o.customer.controller")
public class PrivateImageResponseAdvice implements ResponseBodyAdvice<Object> {
    @Resource private StorageApi storage;
    @Resource private ObjectMapper mapper;
    private static final Set<String> FIELDS=new HashSet<>(Arrays.asList("accountCertification","frontImg","backImg","certificationMaterial","businessLicense"));
    public boolean supports(MethodParameter method,Class<? extends HttpMessageConverter<?>> converter) {
        String name=method.getContainingClass().getSimpleName();
        return name.contains("BankAccount") || name.contains("Certification");
    }
    public Object beforeBodyWrite(Object body,MethodParameter method,MediaType type,Class<? extends HttpMessageConverter<?>> converter,ServerHttpRequest request,ServerHttpResponse response) {
        if(body==null)return null;
        JsonNode tree=mapper.valueToTree(body);List<ObjectNode> parents=new ArrayList<>();List<String> fields=new ArrayList<>();List<String> urls=new ArrayList<>();
        collect(tree,parents,fields,urls);
        if(urls.isEmpty())return body;
        List<String> refreshed=storage.refresh(urls);
        for(int i=0;i<urls.size();i++)parents.get(i).put(fields.get(i),refreshed.get(i));
        return tree;
    }
    private void collect(JsonNode node,List<ObjectNode> parents,List<String> fields,List<String> urls) {
        if(node.isObject()) {
            node.fields().forEachRemaining(entry->{JsonNode value=entry.getValue();
                if(FIELDS.contains(entry.getKey()) && value.isTextual() && (value.asText().contains("/publics/storage/preview/") || value.asText().startsWith("oss://"))) {
                    parents.add((ObjectNode)node);fields.add(entry.getKey());urls.add(value.asText());
                } else collect(value,parents,fields,urls);
            });
        } else if(node.isArray())for(JsonNode child:node)collect(child,parents,fields,urls);
    }
}
