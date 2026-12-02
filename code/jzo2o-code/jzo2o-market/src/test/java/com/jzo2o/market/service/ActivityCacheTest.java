package com.jzo2o.market.service;
import java.time.LocalDateTime;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class ActivityCacheTest {
    private final LocalDateTime start=LocalDateTime.of(2026,11,8,10,0),end=start.plusHours(1);
    @Test void beforeStart(){assertEquals(1,ActivityCache.status(start,end,1,start.minusNanos(1)));}
    @Test void startIsInclusiveDespiteStaleStatus(){assertEquals(2,ActivityCache.status(start,end,1,start));}
    @Test void endIsExclusive(){assertEquals(3,ActivityCache.status(start,end,2,end));}
    @Test void expiredStaleWaiting(){assertEquals(3,ActivityCache.status(start,end,1,end.plusSeconds(1)));}
    @Test void revokedNeverReopens(){assertEquals(4,ActivityCache.status(start,end,4,start.plusMinutes(1)));}
    @Test void stockKeysShareActivitySlot(){assertTrue(ActivityCache.pending(123).contains("{3}"));}
    @Test void tabNumbersDifferFromBusinessStatus() throws Exception {
        org.springframework.data.redis.core.StringRedisTemplate redis=org.mockito.Mockito.mock(org.springframework.data.redis.core.StringRedisTemplate.class);
        org.springframework.data.redis.core.ValueOperations values=org.mockito.Mockito.mock(org.springframework.data.redis.core.ValueOperations.class);
        org.springframework.data.redis.core.HashOperations hashes=org.mockito.Mockito.mock(org.springframework.data.redis.core.HashOperations.class);
        org.mockito.Mockito.when(redis.opsForValue()).thenReturn(values);
        org.mockito.Mockito.when(redis.opsForHash()).thenReturn(hashes);
        com.fasterxml.jackson.databind.ObjectMapper json=new com.fasterxml.jackson.databind.ObjectMapper().findAndRegisterModules();
        com.jzo2o.market.model.dto.response.SeizeCouponInfoResDTO ongoing=new com.jzo2o.market.model.dto.response.SeizeCouponInfoResDTO();
        ongoing.setId(123L);ongoing.setTotalNum(10);ongoing.setStatus(1);
        ongoing.setDistributeStartTime(ActivityCache.now().minusHours(1));ongoing.setDistributeEndTime(ActivityCache.now().plusHours(1));
        org.mockito.Mockito.when(values.get(ActivityCache.LIST)).thenReturn(json.writeValueAsString(java.util.List.of(ongoing)));
        org.mockito.Mockito.when(hashes.get(ActivityCache.stock(123),"123")).thenReturn("9");
        ActivityCache cache=new ActivityCache(null,null,null,redis,null,json);
        assertEquals(2,cache.list(1).get(0).getStatus());
        assertEquals(9,cache.list(1).get(0).getRemainNum());
        assertTrue(cache.list(2).isEmpty());
    }
}
