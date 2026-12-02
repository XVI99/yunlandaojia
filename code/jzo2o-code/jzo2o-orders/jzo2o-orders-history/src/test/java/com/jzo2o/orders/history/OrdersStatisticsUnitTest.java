package com.jzo2o.orders.history;

import com.jzo2o.orders.history.service.*;
import com.jzo2o.orders.history.service.impl.OrdersStatisticsServiceImpl;
import com.jzo2o.orders.history.model.domain.StatDay;
import com.jzo2o.orders.history.model.dto.response.OperationHomePageResDTO;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import org.junit.jupiter.api.*;
import org.springframework.test.util.ReflectionTestUtils;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

class OrdersStatisticsUnitTest {
    OrdersStatisticsServiceImpl service;IStatDayService days;IStatHourService hours;
    @BeforeEach void setup(){service=new OrdersStatisticsServiceImpl();days=mock(IStatDayService.class);hours=mock(IStatHourService.class);ReflectionTestUtils.setField(service,"statDayService",days);ReflectionTestUtils.setField(service,"statHourService",hours);}
    @Test void rejectsReversedRange(){assertThrows(RuntimeException.class,()->service.homePage(LocalDateTime.of(2026,11,10,0,0),LocalDateTime.of(2026,11,9,0,0)));verifyNoInteractions(days,hours);}
    @Test void rejectsMoreThan365CalendarDays(){assertThrows(RuntimeException.class,()->service.homePage(LocalDateTime.of(2025,1,1,0,0),LocalDateTime.of(2026,1,1,0,0)));verifyNoInteractions(days,hours);}
    @Test void emptySingleDayReturns24ZeroBuckets(){OperationHomePageResDTO x=service.homePage(LocalDateTime.of(2026,11,9,0,0),LocalDateTime.of(2026,11,9,23,59));assertEquals(24,x.getOrdersTrend().size());assertEquals(0,x.getTotalOrderNum());assertTrue(x.getOrdersTrend().stream().allMatch(v->v.getCount()==0));}
    @Test void sameDateDoesNotRequireMidnightInput(){assertEquals(24,service.homePage(LocalDateTime.of(2026,11,9,8,0),LocalDateTime.of(2026,11,9,18,0)).getOrdersTrend().size());}
    @Test void multiDayAverageUsesTotalAmountOverTotalCount(){
        StatDay x=new StatDay();x.setEffectiveOrderNum(2);x.setCancelOrderNum(1);x.setCloseOrderNum(1);x.setTotalOrderNum(4);x.setEffectiveOrderTotalAmount(new BigDecimal("100.30"));
        when(days.aggregationByIdRange(20261108L,20261109L)).thenReturn(x);when(days.queryListByIdRange(anyLong(),anyLong())).thenReturn(List.of());
        OperationHomePageResDTO out=service.homePage(LocalDateTime.of(2026,11,8,0,0),LocalDateTime.of(2026,11,9,23,59));
        assertEquals(new BigDecimal("50.15"),out.getRealPayAveragePrice());assertEquals(2,out.getOrdersTrend().size());
    }
}
