package com.jzo2o.foundations.handler;
import com.jzo2o.canal.listeners.AbstractCanalRabbitMqMsgListener;
import com.jzo2o.es.core.ElasticSearchTemplate;
import com.jzo2o.foundations.constants.IndexConstants;
import com.jzo2o.foundations.model.domain.ServeSync;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.ExchangeTypes;
import org.springframework.amqp.rabbit.annotation.*;
import org.springframework.stereotype.Component;
import java.util.List;
@Component
public class ServeCanalDataSyncHandler extends AbstractCanalRabbitMqMsgListener<ServeSync> {
 private final ElasticSearchTemplate es;
 public ServeCanalDataSyncHandler(ElasticSearchTemplate es){this.es=es;}
 @RabbitListener(bindings=@QueueBinding(value=@org.springframework.amqp.rabbit.annotation.Queue(name="canal-mq-jzo2o-foundations",arguments=@Argument(name="x-single-active-consumer",value="true",type="java.lang.Boolean")),exchange=@Exchange(name="exchange.canal-jzo2o",type=ExchangeTypes.TOPIC),key="canal-mq-jzo2o-foundations"),concurrency="1")
 public void onMessage(Message message)throws Exception{parseMsg(message);}
 @Override public void batchSave(List<ServeSync> data){if(!es.opsForDoc().batchInsert(IndexConstants.SERVE,data))throw new IllegalStateException("ES同步失败，消息保留重试");}
 @Override public void batchDelete(List<Long> ids){if(!es.opsForDoc().batchDelete(IndexConstants.SERVE,ids))throw new IllegalStateException("ES删除失败，消息保留重试");}
}
