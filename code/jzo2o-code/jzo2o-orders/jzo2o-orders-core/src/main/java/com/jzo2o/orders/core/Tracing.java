package com.jzo2o.orders.core;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.context.Context;
import io.opentelemetry.context.propagation.TextMapGetter;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
final class Tracing {
    static Map<String,Object> event(String event,String order){Map<String,Object> data=new HashMap<>(Map.of("eventId",event,"orderId",order,"type","ORDER_CREATED"));GlobalOpenTelemetry.getPropagators().getTextMapPropagator().inject(Context.current(),data,(carrier,key,value)->carrier.put(key,value));return data;}
    static Span publish(String payload,ObjectMapper json){
        Map<String,Object> data;try{data=json.readValue(payload,Map.class);}catch(Exception e){data=Map.of();}
        Context parent=GlobalOpenTelemetry.getPropagators().getTextMapPropagator().extract(Context.current(),data,new TextMapGetter<Map<String,Object>>(){public Iterable<String> keys(Map<String,Object> c){return c.keySet();}public String get(Map<String,Object> c,String key){Object value=c.get(key);return value==null?null:value.toString();}});
        return GlobalOpenTelemetry.getTracer("yunlan.fulfillment").spanBuilder("outbox.publish").setParent(parent).setAttribute("order.id",String.valueOf(data.get("orderId"))).setAttribute("event.id",String.valueOf(data.get("eventId"))).startSpan();
    }
}
