package com.jzo2o.orders.manager.service;
import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.model.dto.request.PlaceOrderReqDTO;
import com.jzo2o.orders.manager.service.impl.OrdersCreateServiceImpl;
import java.time.LocalDateTime;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
class OrdersCreateUnitTest {
    final OrdersCreateServiceImpl creation=new OrdersCreateServiceImpl(null,null,null,null,null,null,null);
    @Test void providersCannotImpersonateConsumers(){assertEquals(HttpStatus.FORBIDDEN,assertThrows(ResponseStatusException.class,()->creation.placeOrder(new PlaceOrderReqDTO(),new CourseIdentity.Identity(42,2),null)).getStatus());}
    @Test void invalidRequestsFailBeforeAnyPersistence(){PlaceOrderReqDTO request=new PlaceOrderReqDTO();request.setServeId(1L);request.setAddressBookId(1L);request.setServeStartTime(LocalDateTime.now().plusDays(1));request.setPurNum(0);assertEquals(HttpStatus.BAD_REQUEST,assertThrows(ResponseStatusException.class,()->creation.placeOrder(request,new CourseIdentity.Identity(42,1),null)).getStatus());}
}
