package com.jzo2o.foundations.config;
import com.jzo2o.es.properties.EsProperties;
import org.elasticsearch.client.*;
import org.apache.http.HttpHost;
import org.springframework.context.annotation.*;
@Configuration
public class ServeSearchConfiguration {
 @Bean(destroyMethod="close") public RestHighLevelClient courseSearchClient(EsProperties properties){return new RestHighLevelClient(RestClient.builder(new HttpHost(properties.getHost(),properties.getPort(),"http")));}
}
