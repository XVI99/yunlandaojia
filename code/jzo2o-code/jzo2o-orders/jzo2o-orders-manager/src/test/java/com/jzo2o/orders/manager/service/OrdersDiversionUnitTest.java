package com.jzo2o.orders.manager.service;

import com.jzo2o.api.foundations.*;
import com.jzo2o.api.foundations.dto.response.*;
import com.jzo2o.orders.base.mapper.*;
import com.jzo2o.orders.base.model.domain.*;
import com.jzo2o.orders.base.service.impl.OrdersDiversionCommonServiceImpl;
import java.time.LocalDateTime;
import java.math.BigDecimal;
import org.junit.jupiter.api.*;
import org.springframework.test.util.ReflectionTestUtils;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

/** Validate the two diversion branches without requiring a real payment. */
class OrdersDiversionUnitTest {
    OrdersDiversionCommonServiceImpl service;
    OrdersSeizeMapper seize;OrdersDispatchMapper dispatch;Orders order;
    @BeforeEach void setup(){
        service=new OrdersDiversionCommonServiceImpl();seize=mock(OrdersSeizeMapper.class);dispatch=mock(OrdersDispatchMapper.class);
        RegionApi regions=mock(RegionApi.class);ServeApi catalog=mock(ServeApi.class);
        ReflectionTestUtils.setField(service,"owner",service);ReflectionTestUtils.setField(service,"regionApi",regions);
        ReflectionTestUtils.setField(service,"serveApi",catalog);ReflectionTestUtils.setField(service,"ordersSeizeMapper",seize);ReflectionTestUtils.setField(service,"ordersDispatchMapper",dispatch);
        ConfigRegionInnerResDTO config=new ConfigRegionInnerResDTO();config.setDiversionInterval(180);
        when(regions.findConfigRegionByCityCode("010")).thenReturn(config);
        ServeAggregationResDTO item=new ServeAggregationResDTO();item.setServeTypeId(2L);item.setServeItemName("保洁");item.setServeTypeName("家庭服务");
        when(catalog.findById(3L)).thenReturn(item);
        order=new Orders();order.setId(123L);order.setCityCode("010");order.setServeId(3L);order.setServeItemId(4L);order.setRealPayAmount(BigDecimal.TEN);order.setPurNum(1);
    }
    @Test void nearStartGoesToBothPools(){order.setServeStartTime(LocalDateTime.now().plusHours(1));service.diversion(order);verify(seize).insert(argThat(o->o.getIsTimeOut()==1));verify(dispatch).insert(any(OrdersDispatch.class));}
    @Test void tomorrowGoesOnlyToSeize(){order.setServeStartTime(LocalDateTime.now().plusDays(1));service.diversion(order);verify(seize).insert(argThat(o->o.getIsTimeOut()==0));verifyNoInteractions(dispatch);}
    @Test void expiredOrderDoesNotEnterEitherPool(){order.setServeStartTime(LocalDateTime.now().minusMinutes(1));service.diversion(order);verifyNoInteractions(seize,dispatch);}
    @Test void retryDoesNotInsertDuplicatePoolRows(){order.setServeStartTime(LocalDateTime.now().plusHours(1));when(seize.selectById(123L)).thenReturn(new OrdersSeize());service.diversion(order);verify(seize,never()).insert(any());verifyNoInteractions(dispatch);}
}
