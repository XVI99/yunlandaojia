package com.jzo2o.orders.manager.strategy;
import java.util.Map;
import com.jzo2o.orders.base.enums.OrderStatusEnum;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
public class OrderCancelStrategyManager {
 private final Map<String,OrderCancelStrategy> strategies;
 public OrderCancelStrategyManager(Map<String,OrderCancelStrategy> strategies){this.strategies=strategies;}
 public OrderCancelStrategy select(int type,int status){
  OrderStatusEnum state=OrderStatusEnum.codeOf(status);
  OrderCancelStrategy strategy=state==null?null:strategies.get(type+":"+state.getCode());
  if(strategy==null)throw new ResponseStatusException(HttpStatus.FORBIDDEN,"当前身份不能取消该状态的订单");
  return strategy;
 }
}
