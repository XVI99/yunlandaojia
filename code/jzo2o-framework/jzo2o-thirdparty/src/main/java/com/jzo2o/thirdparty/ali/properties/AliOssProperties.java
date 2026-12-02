package com.jzo2o.thirdparty.ali.properties;

import lombok.Data;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * @author itcast
 */
@Component
@ConfigurationProperties(prefix = "ali.oss")
@ConditionalOnProperty(prefix = "ali.oss", name = "enable", havingValue = "true")
@Data
public class AliOssProperties {

    private String endpoint;
    private String accessKeyId;
    private String accessKeySecret;
    private String bucketName;
    private boolean regionalTransport = false;
    private String previewBaseUrl;
    private long previewTtlSeconds = 900;


    // Nacos bootstrap sources may outrank command-line properties. Local credentials deliberately
    // use an explicit environment override, independent of Spring property-source ordering.
    private String local(String key,String fallback) {
        String value=System.getenv("YUNLAN_OSS_"+key);
        return value==null || value.isBlank()?fallback:value;
    }
    public String getEndpoint(){return local("ENDPOINT",endpoint);}
    public String getBucketName(){return local("BUCKETNAME",bucketName);}
    public String getAccessKeyId(){return local("ACCESSKEYID",accessKeyId);}
    public String getAccessKeySecret(){return local("ACCESSKEYSECRET",accessKeySecret);}
    public boolean isRegionalTransport(){return Boolean.parseBoolean(local("REGIONALTRANSPORT",Boolean.toString(regionalTransport)));}
    public String getPreviewBaseUrl(){return local("PREVIEWBASEURL",previewBaseUrl);}
    public long getPreviewTtlSeconds(){return Long.parseLong(local("PREVIEWTTLSECONDS",Long.toString(previewTtlSeconds)));}
    public void logTarget(){
        org.slf4j.LoggerFactory.getLogger(AliOssProperties.class).info("OSS bucket={}, endpoint={}, regionalTransport={}",getBucketName(),getEndpoint(),isRegionalTransport());
    }
}