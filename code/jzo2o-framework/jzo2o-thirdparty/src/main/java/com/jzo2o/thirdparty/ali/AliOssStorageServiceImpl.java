package com.jzo2o.thirdparty.ali;

import com.jzo2o.thirdparty.core.storage.StorageService;
import com.jzo2o.thirdparty.ali.properties.AliOssProperties;
import com.aliyun.oss.*;
import com.aliyun.oss.model.OSSObject;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.condition.ConditionalOnBean;
import org.springframework.stereotype.Service;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.io.InputStream;
import java.util.*;

@Service
@ConditionalOnBean(AliOssProperties.class)
public class AliOssStorageServiceImpl implements StorageService {
    @Autowired private AliOssProperties properties;

    private OSS client() {
        properties.logTarget();
        String endpoint=properties.getEndpoint();
        if (!endpoint.startsWith("https://")) endpoint="https://"+endpoint.replaceFirst("^http://", "");
        URI regional=URI.create(endpoint);
        ClientBuilderConfiguration config=new ClientBuilderConfiguration();
        config.setConnectionTimeout(10000); config.setSocketTimeout(15000); config.setMaxErrorRetry(1);
        return new OSSClientBuilder().build(endpoint,properties.getAccessKeyId(),properties.getAccessKeySecret(),config);
    }

    @Override public String upload(String extension,InputStream inputStream) {
        String key=UUID.randomUUID()+extension.toLowerCase(Locale.ROOT);
        OSS client=client();
        try {
            if(properties.isRegionalTransport()) regionalExchange(client,key,HttpMethod.PUT,inputStream.readAllBytes());
            else client.putObject(properties.getBucketName(),key,inputStream);
            return url(key);
        } catch(java.io.IOException e) {
            throw new IllegalStateException("图片读取失败");
        } catch(OSSException e) {
            throw new IllegalStateException("OSS上传失败，错误码："+e.getErrorCode());
        } catch(ClientException e) {
            throw new IllegalStateException("OSS连接失败，请检查网络及域名配置");
        } finally {client.shutdown();}
    }

    public String refresh(String existing) {
        String prefix="oss://"+properties.getBucketName()+"/";
        if(existing!=null && existing.startsWith(prefix)) {
            String key=existing.substring(prefix.length());
            return validKey(key)?url(key):existing;
        }
        String base=properties.getPreviewBaseUrl();
        if(existing==null || base==null || !existing.startsWith(base+"/")) return existing;
        URI uri=URI.create(existing); String key=uri.getPath().substring(uri.getPath().lastIndexOf('/')+1);
        Map<String,String> query=new HashMap<>();
        if(uri.getRawQuery()!=null) for(String pair:uri.getRawQuery().split("&")) {
            String[] parts=pair.split("=",2);if(parts.length==2)query.put(parts[0],parts[1]);
        }
        try {
            long expires=Long.parseLong(query.get("expires"));
            // A stored, previously valid link can be renewed after expiry; arbitrary unsigned keys cannot.
            if(!validKey(key) || !same(signature(key,expires),query.get("signature"))) return existing;
            return url(key);
        } catch(RuntimeException e) {return existing;}
    }

    public String reference(String existing) {
        String base=properties.getPreviewBaseUrl();
        if(existing==null || base==null || !existing.startsWith(base+"/"))return existing;
        URI uri=URI.create(existing);String key=uri.getPath().substring(uri.getPath().lastIndexOf('/')+1);
        Map<String,String> query=new HashMap<>();
        if(uri.getRawQuery()!=null)for(String pair:uri.getRawQuery().split("&")) {
            String[] parts=pair.split("=",2);if(parts.length==2)query.put(parts[0],parts[1]);
        }
        try {
            if(validKey(key) && same(signature(key,Long.parseLong(query.get("expires"))),query.get("signature")))
                return "oss://"+properties.getBucketName()+"/"+key;
        } catch(RuntimeException ignored) { }
        throw new SecurityException("图片引用签名不合法");
    }

    private String url(String key) {
        String base=properties.getPreviewBaseUrl();
        if(base!=null && !base.isBlank()) {
            long expires=System.currentTimeMillis()/1000+Math.max(1,properties.getPreviewTtlSeconds());
            return base+"/"+key+"?expires="+expires+"&signature="+signature(key,expires);
        }
        OSS client=client();
        try {return client.generatePresignedUrl(properties.getBucketName(),key,new Date(System.currentTimeMillis()+900000)).toString();}
        finally {client.shutdown();}
    }

    public byte[] preview(String key,long expires,String signature) {
        if(!validKey(key) || expires<System.currentTimeMillis()/1000 || !same(signature(key,expires),signature))
            throw new SecurityException("图片链接无效或已过期");
        OSS client=client();
        try {
            if(properties.isRegionalTransport()) return regionalExchange(client,key,HttpMethod.GET,null);
            try(OSSObject object=client.getObject(properties.getBucketName(),key);InputStream stream=object.getObjectContent()) {
                return stream.readAllBytes();
            }
        } catch(Exception e) {throw new IllegalStateException("图片读取失败");}
        finally {client.shutdown();}
    }

    // Local proxy DNS cannot reach the bucket hostname. Use an SDK-signed request through
    // the HTTPS regional endpoint, preserving the virtual Host and all signature parameters.
    // Certificate validation remains enabled; redirects are disabled to protect signed requests.
    private byte[] regionalExchange(OSS signer,String key,HttpMethod method,byte[] payload) {
        com.aliyun.oss.model.GeneratePresignedUrlRequest signing=new com.aliyun.oss.model.GeneratePresignedUrlRequest(properties.getBucketName(),key,method);
        signing.setExpiration(new Date(System.currentTimeMillis()+60000));
        String contentType=key.endsWith(".png")?"image/png":key.endsWith(".webp")?"image/webp":"image/jpeg";
        if(payload!=null)signing.setContentType(contentType);
        java.net.URL signed=signer.generatePresignedUrl(signing);
        String endpoint=properties.getEndpoint().replaceFirst("^https?://", "");
        URI target=URI.create("https://"+endpoint+signed.getPath()+"?"+signed.getQuery());
        org.apache.http.client.methods.HttpRequestBase request;
        if(method==HttpMethod.PUT) {
            org.apache.http.client.methods.HttpPut put=new org.apache.http.client.methods.HttpPut(target);
            put.setEntity(new org.apache.http.entity.ByteArrayEntity(payload,org.apache.http.entity.ContentType.create(contentType)));
            request=put;
        } else request=new org.apache.http.client.methods.HttpGet(target);
        request.setHeader("Host",signed.getHost());
        org.apache.http.client.config.RequestConfig timeouts=org.apache.http.client.config.RequestConfig.custom()
            .setConnectTimeout(10000).setSocketTimeout(15000).setConnectionRequestTimeout(10000).build();
        try(org.apache.http.impl.client.CloseableHttpClient http=org.apache.http.impl.client.HttpClients.custom()
                .setDefaultRequestConfig(timeouts).disableRedirectHandling().disableAutomaticRetries().build();
            org.apache.http.client.methods.CloseableHttpResponse response=http.execute(request)) {
            int status=response.getStatusLine().getStatusCode();
            if(status!=200) throw new IllegalStateException("OSS请求失败，HTTP状态："+status);
            return response.getEntity()==null?new byte[0]:org.apache.http.util.EntityUtils.toByteArray(response.getEntity());
        } catch(java.io.IOException error) {throw new IllegalStateException("OSS区域HTTPS连接失败");}
    }

    private boolean validKey(String key) {return key!=null && key.matches("[0-9a-f-]{36}\\.(png|jpg|jpeg|webp)");}
    private boolean same(String a,String b) {return b!=null && MessageDigest.isEqual(a.getBytes(StandardCharsets.UTF_8),b.getBytes(StandardCharsets.UTF_8));}
    private String signature(String key,long expires) {
        try {
            Mac mac=Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(properties.getAccessKeySecret().getBytes(StandardCharsets.UTF_8),"HmacSHA256"));
            return Base64.getUrlEncoder().withoutPadding().encodeToString(mac.doFinal((properties.getBucketName()+"/"+key+"\n"+expires).getBytes(StandardCharsets.UTF_8)));
        } catch(Exception e) {throw new IllegalStateException("图片签名失败");}
    }
}
