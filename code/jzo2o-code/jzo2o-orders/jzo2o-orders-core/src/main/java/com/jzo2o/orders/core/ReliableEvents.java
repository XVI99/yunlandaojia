package com.jzo2o.orders.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
import java.util.Map;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.slf4j.*;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class ReliableEvents {
    static final String EXCHANGE="yunlan.fulfillment",QUEUE="yunlan.fulfillment.orders",DEAD="yunlan.fulfillment.dead";
    private static final Logger log=LoggerFactory.getLogger(ReliableEvents.class);
    private final JdbcTemplate db;private final TransactionTemplate tx;private final RabbitTemplate mq;
    private final ObjectMapper json;private final MeterRegistry metrics; private final int maxAttempts;private final boolean faultsEnabled;
    ReliableEvents(JdbcTemplate db,TransactionTemplate tx,RabbitTemplate mq,ObjectMapper json,MeterRegistry metrics,
                   @Value("${app.max-attempts}") int maxAttempts,@Value("${app.faults-enabled}") boolean faultsEnabled){
        this.db=db;this.tx=tx;this.mq=mq;this.json=json;this.metrics=metrics;this.maxAttempts=maxAttempts;this.faultsEnabled=faultsEnabled;
    }
    @Configuration static class Topology {
        @Bean Declarables queues(){
            DirectExchange main=new DirectExchange(EXCHANGE),dead=new DirectExchange(DEAD);
            Queue q=QueueBuilder.durable(QUEUE).deadLetterExchange(DEAD).deadLetterRoutingKey("failed").build();
            Queue dlq=QueueBuilder.durable(DEAD).build();
            return new Declarables(main,dead,q,dlq,BindingBuilder.bind(q).to(main).with("created"),BindingBuilder.bind(dlq).to(dead).with("failed"));
        }
    }
    boolean fault(String order,String type){return faultsEnabled && db.queryForObject("SELECT COUNT(*) FROM f_faults WHERE order_id=? AND fault_type=? AND enabled=1",Integer.class,order,type)>0;}
    @Scheduled(fixedDelay=1000,initialDelay=2000)
    public void dispatch(){
        String lease=UUID.randomUUID().toString();
        db.update("UPDATE f_outbox SET status='IN_FLIGHT',lease_owner=?,lease_until=DATE_ADD(NOW(6),INTERVAL 60 SECOND) WHERE (status='PENDING' AND next_attempt_at<=NOW(6)) OR (status='IN_FLIGHT' AND lease_until<NOW(6)) LIMIT 10",lease);
        for(Map<String,Object> row:db.queryForList("SELECT * FROM f_outbox WHERE lease_owner=? AND status='IN_FLIGHT'",lease)){
            String id=row.get("id").toString(),order=row.get("order_id").toString();
            io.opentelemetry.api.trace.Span trace=Tracing.publish(row.get("payload").toString(),json);
            try(io.opentelemetry.context.Scope traceScope=trace.makeCurrent()){
                if(fault(order,"PUBLISH_FAILURE"))throw new IllegalStateException("injected publisher failure before send");
                CorrelationData correlation=new CorrelationData(id);
                Message msg=MessageBuilder.withBody(row.get("payload").toString().getBytes(java.nio.charset.StandardCharsets.UTF_8))
                        .setContentType("application/json").setDeliveryMode(MessageDeliveryMode.PERSISTENT).setMessageId(id).build();
                mq.send(EXCHANGE,"created",msg,correlation);
                if(!correlation.getFuture().get(5,TimeUnit.SECONDS).isAck() || correlation.getReturned()!=null)throw new IllegalStateException("broker rejected or unroutable event");
                db.update("UPDATE f_outbox SET status='SENT',sent_at=NOW(6),last_error=NULL,lease_owner=NULL,lease_until=NULL WHERE id=? AND lease_owner=?",id,lease);
                metrics.counter("outbox.deliveries","result","confirmed").increment();
            }catch(Exception e){
                int attempts=((Number)row.get("attempts")).intValue()+1;
                db.update("UPDATE f_outbox SET status=?,attempts=?,next_attempt_at=DATE_ADD(NOW(6),INTERVAL ? SECOND),last_error=?,lease_owner=NULL,lease_until=NULL WHERE id=? AND lease_owner=?",attempts>=maxAttempts?"DEAD":"PENDING",attempts,Math.min(30,1<<Math.min(attempts,4)),e.getClass().getSimpleName()+": "+String.valueOf(e.getMessage()).substring(0,Math.min(800,String.valueOf(e.getMessage()).length())),id,lease);
                metrics.counter("outbox.deliveries","result","failed").increment();log.warn("event={} order={} delivery failed: {}",id,order,e.getClass().getSimpleName());
            }finally{trace.end();}
        }
    }
    @RabbitListener(queues=QUEUE)
    public void consume(Message message) throws Exception{
        Map<?,?> body=json.readValue(message.getBody(),Map.class);
        Object event=body.get("eventId"),order=body.get("orderId");
        if(event==null||order==null||!"ORDER_CREATED".equals(body.get("type")))throw new IllegalArgumentException("invalid event schema");
        if(fault(order.toString(),"CONSUMER_FAILURE"))throw new IllegalStateException("injected consumer failure");
        tx.executeWithoutResult(t->{
            if(db.queryForObject("SELECT COUNT(*) FROM f_consumed WHERE event_id=?",Integer.class,event)>0){metrics.counter("events.consumed","result","duplicate").increment();return;}
            // Lock the order before inserting the deduplication record. Unknown payloads roll back, never acknowledge.
            List<Map<String,Object>> found=db.queryForList("SELECT id,status FROM f_orders WHERE id=? FOR UPDATE",order);
            if(found.isEmpty())throw new IllegalArgumentException("event refers to missing order");
            if(db.update("INSERT IGNORE INTO f_consumed(event_id,order_id) VALUES(?,?)",event,order)==0){metrics.counter("events.consumed","result","duplicate").increment();return;}
            if(!"CANCELLED".equals(found.get(0).get("status"))){
                db.update("INSERT IGNORE INTO f_fulfillment(order_id,event_id) VALUES(?,?)",order,event);
                if(!fault(order.toString(),"STATE_NOT_ADVANCED"))db.update("UPDATE f_orders SET status='READY',version=version+1,updated_at=NOW(6) WHERE id=? AND status='PENDING'",order);
            }
            metrics.counter("events.consumed","result","applied").increment();
        });
        log.info("event={} order={} consumption committed",event,order);
    }
}
