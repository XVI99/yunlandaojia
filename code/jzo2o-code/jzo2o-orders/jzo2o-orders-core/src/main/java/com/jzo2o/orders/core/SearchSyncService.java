package com.jzo2o.orders.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.beans.factory.annotation.*;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.context.annotation.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

@Service
public class SearchSyncService {
    static final String EXCHANGE="yunlan.catalog.canal",QUEUE="yunlan.catalog.index",DEAD="yunlan.catalog.dead";
    private final JdbcTemplate db,catalog;private final ObjectMapper json;private final RestTemplate http;private final String es;private final StringRedisTemplate redis;private volatile boolean indexReady;
    SearchSyncService(JdbcTemplate db,@Qualifier("catalogJdbc")JdbcTemplate catalog,ObjectMapper json,StringRedisTemplate redis,@Value("${spring.redis.host}")String host,@Value("${app.search-index:yunlan_services_v2}")String index){this.db=db;this.catalog=catalog;this.json=json;this.redis=redis;if(!index.matches("[a-z0-9_-]+"))throw new IllegalArgumentException("invalid search index");this.es="http://"+host+":9200/"+index;this.http=new RestTemplateBuilder().setConnectTimeout(java.time.Duration.ofSeconds(2)).setReadTimeout(java.time.Duration.ofSeconds(3)).build();}
    @Configuration static class Topology {
        @Bean Declarables searchQueues(){DirectExchange exchange=new DirectExchange(EXCHANGE),dead=new DirectExchange(DEAD);org.springframework.amqp.core.Queue q=QueueBuilder.durable(QUEUE).deadLetterExchange(DEAD).deadLetterRoutingKey("failed").build(),d=QueueBuilder.durable(DEAD).build();return new Declarables(exchange,dead,q,d,BindingBuilder.bind(q).to(exchange).with(QUEUE),BindingBuilder.bind(d).to(dead).with("failed"));}
    }
    // 初始化索引映射及存量文档；业务修改由基础服务的数据库事务直接产生变更。
    @EventListener(ApplicationReadyEvent.class)
    public void initializeIndex(){
        ensureIndex();
        String last="";
        while(true){
            List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_search_sync WHERE doc_id>? ORDER BY doc_id LIMIT 100",last);
            if(rows.isEmpty())break;
            for(Map<String,Object> row:rows){index(row.get("doc_id").toString(),row.get("doc_json").toString(),((Number)row.get("revision")).longValue());last=row.get("doc_id").toString();}
        }
    }
    private synchronized void ensureIndex(){
        if(indexReady)return;
        Map<String,Object> properties=new HashMap<>();
        for(String field:List.of("id","cityCode","serveItemId","serveTypeId"))properties.put(field,Map.of("type","keyword"));
        for(String field:List.of("serveItemName","serveTypeName"))properties.put(field,Map.of("type","text","analyzer","ik_max_word","search_analyzer","ik_smart"));
        for(String field:List.of("serveItemSortNum","serveTypeSortNum","isHot","unit"))properties.put(field,Map.of("type","integer"));
        for(String field:List.of("serveItemImg","serveItemIcon","serveTypeImg","serveTypeIcon","detailImg"))properties.put(field,Map.of("type","keyword","index",false));
        properties.put("deleted",Map.of("type","boolean"));properties.put("price",Map.of("type","double"));properties.put("hotTimeStamp",Map.of("type","long"));
        try{http.put(es,Map.of("mappings",Map.of("properties",properties)));}
        catch(org.springframework.web.client.HttpClientErrorException e){
            if(e.getStatusCode()!=HttpStatus.BAD_REQUEST||!e.getResponseBodyAsString().contains("resource_already_exists_exception"))throw e;
        }
        // 旧索引不能原地修改 analyzer；不匹配时明确失败，使用新索引名迁移。
        Map<?,?> mapping=http.getForObject(es+"/_mapping",Map.class);
        for(Object value:mapping.values()){
            Map<?,?> fields=(Map<?,?>)((Map<?,?>)((Map<?,?>)value).get("mappings")).get("properties");
            for(String field:List.of("serveItemName","serveTypeName")){
                Map<?,?> definition=(Map<?,?>)fields.get(field);
                if(definition==null||!"ik_max_word".equals(definition.get("analyzer"))||!"ik_smart".equals(definition.get("search_analyzer")))throw new IllegalStateException("搜索索引分词映射不匹配，请迁移到新索引");
            }
        }
        indexReady=true;
    }
    public void upsert(String id,Map<String,Object> document){
        try{String payload=json.writeValueAsString(new TreeMap<>(document)),checksum=OrderService.hash(payload);
            db.update("INSERT INTO f_search_sync(doc_id,doc_json,checksum) VALUES(?,?,?) ON DUPLICATE KEY UPDATE revision=IF(checksum<>VALUES(checksum),revision+1,revision),doc_json=IF(checksum<>VALUES(checksum),VALUES(doc_json),doc_json),updated_at=IF(checksum<>VALUES(checksum),NOW(6),updated_at),checksum=VALUES(checksum)",id,payload,checksum);
        }catch(com.fasterxml.jackson.core.JsonProcessingException e){throw new IllegalArgumentException("invalid document");}
    }
    @RabbitListener(queues=QUEUE)
    @SuppressWarnings("unchecked") public void consume(org.springframework.amqp.core.Message message)throws Exception{
        Map<String,Object> envelope=json.readValue(message.getBody(),Map.class);if(!"f_search_sync".equals(envelope.get("table")))return;
        Object data=envelope.get("data");if(!(data instanceof List))return;
        for(Object value:(List<?>)data){Map<String,Object> row=(Map<String,Object>)value;String id=row.get("doc_id").toString();index(id,row.get("doc_json").toString(),Long.parseLong(row.get("revision").toString()));}
    }
    private void index(String id,String payload,long revision){
        ensureIndex();
        HttpHeaders headers=new HttpHeaders();headers.setContentType(MediaType.APPLICATION_JSON);
        try{http.exchange(es+"/_doc/"+id+"?version="+revision+"&version_type=external_gte",HttpMethod.PUT,new HttpEntity<>(payload,headers),String.class);}catch(org.springframework.web.client.HttpClientErrorException e){if(e.getStatusCode()!=HttpStatus.CONFLICT)throw e;}
        // Booking independently verifies authoritative DB pricing before the transaction.
        redis.delete("fulfillment:catalog:"+id);
    }
    public Object compensate(String id){Map<String,Object> row=db.queryForMap("SELECT * FROM f_search_sync WHERE doc_id=?",id);index(id,row.get("doc_json").toString(),((Number)row.get("revision")).longValue());return Map.of("reindexed",true,"revision",row.get("revision"));}
    @SuppressWarnings("unchecked") public Object search(Map<String,String> q){
        String city=q.get("cityCode");
        if(city==null||!city.matches("[0-9]{3,12}"))throw OrderService.reject(HttpStatus.BAD_REQUEST,"必须提供有效的城市编码");
        List<Object> filters=new ArrayList<>();filters.add(Map.of("term",Map.of("deleted",false)));
        for(String key:List.of("cityCode","serveTypeId","serveItemId"))if(q.containsKey(key)&&!q.get(key).isBlank())filters.add(Map.of("term",Map.of(key,q.get(key))));
        Map<String,Object> bool=new HashMap<>();bool.put("filter",filters);String word=q.getOrDefault("keyWord",q.getOrDefault("keyword",""));if(!word.isBlank())bool.put("must",Map.of("multi_match",Map.of("query",word,"fields",List.of("serveItemName","serveTypeName"),"operator","and")));
        int size,page;
        try{size=Math.max(1,Math.min(100,Integer.parseInt(q.getOrDefault("pageSize","10"))));page=Math.max(1,Integer.parseInt(q.getOrDefault("pageNo",q.getOrDefault("pageNum","1"))));}
        catch(NumberFormatException e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"分页参数必须为整数");}
        Map<String,Object> response=http.postForObject(es+"/_search",Map.of("query",Map.of("bool",bool),"size",size,"from",Math.min(9900L,((long)page-1)*size),"sort",List.of(Map.of("serveItemSortNum",Map.of("order","asc","missing","_last")),Map.of("id","asc"))),Map.class);
        Map<String,Object> hits=(Map<String,Object>)response.get("hits");List<Object> list=new ArrayList<>();for(Object hit:(List<?>)hits.get("hits"))list.add(((Map<?,?>)hit).get("_source"));return Map.of("list",list,"total",((Map<?,?>)hits.get("total")).get("value"),"pageNo",page,"pageSize",size);
    }
}
