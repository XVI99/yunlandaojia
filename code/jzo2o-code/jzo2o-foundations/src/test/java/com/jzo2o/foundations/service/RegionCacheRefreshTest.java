package com.jzo2o.foundations.service;

import com.jzo2o.common.expcetions.ForbiddenOperationException;
import com.jzo2o.common.model.CurrentUserInfo;
import com.jzo2o.mvc.utils.UserContext;
import com.jzo2o.foundations.constants.RedisConstants;
import com.jzo2o.foundations.controller.operation.RegionController;
import com.jzo2o.foundations.mapper.RegionMapper;
import com.jzo2o.foundations.mapper.CityDirectoryMapper;
import com.jzo2o.foundations.model.domain.Region;
import com.jzo2o.foundations.service.impl.RegionServiceImpl;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.cache.Cache;
import org.springframework.cache.CacheManager;
import org.springframework.cache.annotation.EnableCaching;
import org.springframework.cache.concurrent.ConcurrentMapCacheManager;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Verify the HTTP delegation and real Spring cache advice, including invalid-ID isolation. */
@SpringJUnitConfig(RegionCacheRefreshTest.Config.class)
class RegionCacheRefreshTest {
    private static final long REGION = 101L, OTHER = 202L;
    private static final List<String> REGIONAL = List.of(RedisConstants.CacheName.SERVE_ICON,
            RedisConstants.CacheName.HOT_SERVE, RedisConstants.CacheName.SERVE_TYPE);
    @Autowired IRegionService service;
    @Autowired RegionMapper mapper;
    @Autowired CacheManager manager;
    private MockMvc http;

    @Configuration
    @EnableCaching
    static class Config {
        @Bean RegionMapper regionMapper() { return mock(RegionMapper.class); }
        @Bean CityDirectoryMapper cityDirectoryMapper() { return mock(CityDirectoryMapper.class); }
        @Bean IConfigRegionService configRegionService() { return mock(IConfigRegionService.class); }
        @Bean IServeService serveService() { return mock(IServeService.class); }
        @Bean IRegionService regionService(RegionMapper mapper) {
            RegionServiceImpl service = new RegionServiceImpl();
            ReflectionTestUtils.setField(service, "baseMapper", mapper);
            return service;
        }
        @Bean(name = RedisConstants.CacheManager.FOREVER)
        CacheManager cacheManager() { return new ConcurrentMapCacheManager(); }
    }

    @BeforeEach
    void prepare() {
        UserContext.set(new CurrentUserInfo(1L,"operator",null,4));
        reset(mapper);
        manager.getCacheNames().forEach(name -> manager.getCache(name).clear());
        Region region = new Region(); region.setId(REGION);
        when(mapper.selectById(REGION)).thenReturn(region);
        for (String name : REGIONAL) {
            manager.getCache(name).put(REGION, "stale-region");
            manager.getCache(name).put(OTHER, "keep-other-region");
        }
        manager.getCache(RedisConstants.CacheName.JZ_CACHE).put("ACTIVE_REGIONS", "stale-list");
        manager.getCache(RedisConstants.CacheName.JZ_CACHE).put("UNRELATED", "keep");
        manager.getCache(RedisConstants.CacheName.SERVE_ITEM).put(REGION, "keep-global-item");
        RegionController controller = new RegionController();
        ReflectionTestUtils.setField(controller, "regionService", service);
        http = MockMvcBuilders.standaloneSetup(controller).build();
    }

    @AfterEach void clearIdentity(){UserContext.clear();}

    @Test void customerCannotEvictRegionalCaches() {
        UserContext.set(new CurrentUserInfo(2L,"customer",null,1));
        Exception failure=assertThrows(Exception.class,()->http.perform(put("/operation/region/refreshRegionRelateCaches/{id}",REGION)));
        assertTrue(failure.getCause() instanceof ForbiddenOperationException);
        assertNotNull(manager.getCache(RedisConstants.CacheName.JZ_CACHE).get("ACTIVE_REGIONS"));
        for(String name:REGIONAL)assertNotNull(manager.getCache(name).get(REGION));
    }

    @Test
    void httpRefreshEvictsOnlyItsRegionAndSharedDiscovery() throws Exception {
        http.perform(put("/operation/region/refreshRegionRelateCaches/{id}", REGION))
                .andExpect(status().isOk());
        assertNull(manager.getCache(RedisConstants.CacheName.JZ_CACHE).get("ACTIVE_REGIONS"));
        for (String name : REGIONAL) {
            assertNull(manager.getCache(name).get(REGION));
            assertEquals("keep-other-region", manager.getCache(name).get(OTHER, String.class));
        }
        assertEquals("keep", manager.getCache(RedisConstants.CacheName.JZ_CACHE).get("UNRELATED", String.class));
        assertEquals("keep-global-item", manager.getCache(RedisConstants.CacheName.SERVE_ITEM).get(REGION, String.class));
    }

    @Test
    void invalidRegionDoesNotEvictExistingCaches() {
        assertThrows(ForbiddenOperationException.class, () -> service.refreshRegionRelateCaches(999L));
        assertThrows(ForbiddenOperationException.class, () -> service.refreshRegionRelateCaches(0L));
        assertThrows(ForbiddenOperationException.class, () -> service.refreshRegionRelateCaches(null));
        assertNotNull(manager.getCache(RedisConstants.CacheName.JZ_CACHE).get("ACTIVE_REGIONS"));
        for (String name : REGIONAL) assertNotNull(manager.getCache(name).get(REGION));
    }

    @Test
    void repeatedRefreshAllowsLazyRebuildWithoutWritingPlaceholders() {
        service.refreshRegionRelateCaches(REGION);
        Cache cache = manager.getCache(RedisConstants.CacheName.SERVE_ICON);
        assertEquals("fresh-from-db", cache.get(REGION, () -> "fresh-from-db"));
        service.refreshRegionRelateCaches(REGION);
        assertNull(cache.get(REGION));
        service.refreshRegionRelateCaches(REGION);
        assertNull(cache.get(REGION));
    }
}
