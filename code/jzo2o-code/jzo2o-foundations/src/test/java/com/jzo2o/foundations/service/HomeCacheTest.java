package com.jzo2o.foundations.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.jzo2o.api.foundations.dto.response.RegionSimpleResDTO;
import com.jzo2o.common.expcetions.ForbiddenOperationException;
import com.jzo2o.foundations.constants.RedisConstants;
import com.jzo2o.foundations.handler.SpringCacheSyncHandler;
import com.jzo2o.foundations.mapper.CityDirectoryMapper;
import com.jzo2o.foundations.mapper.RegionMapper;
import com.jzo2o.foundations.mapper.ServeItemMapper;
import com.jzo2o.foundations.mapper.ServeMapper;
import com.jzo2o.foundations.model.domain.Region;
import com.jzo2o.foundations.model.domain.Serve;
import com.jzo2o.foundations.model.dto.response.ServeAggregationSimpleResDTO;
import com.jzo2o.foundations.service.impl.RegionServiceImpl;
import com.jzo2o.foundations.service.impl.ServeServiceImpl;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.cache.Cache;
import org.springframework.cache.CacheManager;
import org.springframework.cache.annotation.EnableCaching;
import org.springframework.cache.concurrent.ConcurrentMapCache;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.test.util.ReflectionTestUtils;
import org.apache.ibatis.builder.MapperBuilderAssistant;

import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/** Exercise actual Spring cache advice without starting infrastructure or a web server. */
@SpringJUnitConfig(HomeCacheTest.Config.class)
class HomeCacheTest {
    private static final long REGION = 101L, OTHER = 202L;
    @Autowired IRegionService regions;
    @Autowired IServeService serves;
    @Autowired RegionMapper regionMapper;
    @Autowired ServeMapper serveMapper;
    @Autowired SpringCacheSyncHandler job;
    @Autowired @Qualifier(RedisConstants.CacheManager.FOREVER) RecordingManager forever;
    @Autowired @Qualifier(RedisConstants.CacheManager.THIRTY_MINUTES) RecordingManager shortLived;

    @Configuration
    @EnableCaching
    static class Config {
        @Bean CatalogSearchProjection searchProjection() { return mock(CatalogSearchProjection.class); }
        @Bean RegionMapper regionMapper() { return mock(RegionMapper.class); }
        @Bean ServeMapper serveMapper() { return mock(ServeMapper.class); }
        @Bean ServeItemMapper serveItemMapper() { return mock(ServeItemMapper.class); }
        @Bean CityDirectoryMapper cityDirectoryMapper() { return mock(CityDirectoryMapper.class); }
        @Bean IConfigRegionService configRegionService() { return mock(IConfigRegionService.class); }
        @Bean SharedStore sharedStore() { return new SharedStore(); }
        @Bean(name = RedisConstants.CacheManager.FOREVER) @Primary
        RecordingManager forever(SharedStore store) { return new RecordingManager(store); }
        @Bean(name = RedisConstants.CacheManager.THIRTY_MINUTES)
        RecordingManager shortLived(SharedStore store) { return new RecordingManager(store); }
        @Bean IRegionService regionService(RegionMapper mapper) {
            RegionServiceImpl service = new RegionServiceImpl();
            ReflectionTestUtils.setField(service, "baseMapper", mapper);
            return service;
        }
        @Bean IServeService serveService(ServeMapper mapper) {
            ServeServiceImpl service = new ServeServiceImpl();
            ReflectionTestUtils.setField(service, "baseMapper", mapper);
            return service;
        }
        @Bean SpringCacheSyncHandler job(
                @Qualifier(RedisConstants.CacheManager.FOREVER) CacheManager manager,
                IRegionService regions, IServeService serves) {
            return new SpringCacheSyncHandler(manager, regions, serves);
        }
    }

    // Both manager views share storage, as their production Redis keys do, but record writes separately.
    static class SharedStore {
        final Map<String, ConcurrentMap<Object, Object>> data = new ConcurrentHashMap<>();
    }
    static class RecordingManager implements CacheManager {
        final SharedStore store;
        final Map<String, Cache> caches = new ConcurrentHashMap<>();
        int writes;
        RecordingManager(SharedStore store) { this.store = store; }
        @Override public Cache getCache(String name) {
            return caches.computeIfAbsent(name, key -> new ConcurrentMapCache(
                    key, store.data.computeIfAbsent(key, ignored -> new ConcurrentHashMap<>()), true) {
                @Override public void put(Object key, Object value) {
                    writes++;
                    super.put(key, value);
                }
            });
        }
        @Override public Collection<String> getCacheNames() { return caches.keySet(); }
    }

    @BeforeAll static void prepareMappingMetadata() {
        // Lambda wrappers need entity metadata even when no real SqlSession is created.
        MapperBuilderAssistant builder = new MapperBuilderAssistant(new MybatisConfiguration(), "cache-test");
        TableInfoHelper.initTableInfo(builder, Region.class);
        TableInfoHelper.initTableInfo(builder, Serve.class);
    }

    @BeforeEach void prepare() {
        reset(regionMapper, serveMapper);
        forever.store.data.values().forEach(Map::clear);
        forever.writes = shortLived.writes = 0;
        when(regionMapper.selectById(REGION)).thenReturn(activeRegion(REGION));
        when(regionMapper.selectById(OTHER)).thenReturn(activeRegion(OTHER));
    }

    @Test void nonEmptyHotListIsCachedWithoutMixingRegions() {
        List<ServeAggregationSimpleResDTO> first = List.of(new ServeAggregationSimpleResDTO());
        List<ServeAggregationSimpleResDTO> other = List.of(new ServeAggregationSimpleResDTO());
        when(serveMapper.findServeListByRegionId(REGION)).thenReturn(first);
        when(serveMapper.findServeListByRegionId(OTHER)).thenReturn(other);

        assertSame(first, serves.hotServeList(REGION));
        assertSame(first, serves.hotServeList(REGION));
        assertSame(other, serves.hotServeList(OTHER));
        verify(serveMapper, times(1)).findServeListByRegionId(REGION);
        verify(serveMapper, times(1)).findServeListByRegionId(OTHER);
        assertEquals(2, forever.writes);
        assertEquals(0, shortLived.writes);
    }

    @Test void emptyHotListUsesShortLivedManagerAndAvoidsRepeatedQueries() {
        when(serveMapper.findServeListByRegionId(REGION)).thenReturn(Collections.emptyList());
        assertTrue(serves.hotServeList(REGION).isEmpty());
        assertTrue(serves.hotServeList(REGION).isEmpty());
        verify(serveMapper, times(1)).findServeListByRegionId(REGION);
        assertEquals(1, shortLived.writes);
        assertEquals(0, forever.writes);
    }

    @Test void inactiveRegionDoesNotQueryHotServices() {
        Region region = activeRegion(REGION);
        region.setActiveStatus(1);
        when(regionMapper.selectById(REGION)).thenReturn(region);
        assertTrue(serves.hotServeList(REGION).isEmpty());
        verifyNoInteractions(serveMapper);
        assertEquals(1, shortLived.writes);
    }

    @Test void successfulDeactivationEvictsOwnHotCacheAndKeepsOtherRegion() {
        seedRegionalCaches();
        when(serveMapper.selectCount(any())).thenReturn(0);
        when(regionMapper.update(isNull(), any())).thenReturn(1);
        regions.deactivate(REGION);
        assertNull(cache(RedisConstants.CacheName.JZ_CACHE).get("ACTIVE_REGIONS"));
        assertNull(cache(RedisConstants.CacheName.SERVE_ICON).get(REGION));
        assertNull(cache(RedisConstants.CacheName.HOT_SERVE).get(REGION));
        assertEquals("keep", cache(RedisConstants.CacheName.HOT_SERVE).get(OTHER, String.class));
    }

    @Test void rejectedDeactivationDoesNotClearCaches() {
        seedRegionalCaches();
        when(serveMapper.selectCount(any())).thenReturn(1);
        assertThrows(ForbiddenOperationException.class, () -> regions.deactivate(REGION));
        assertNotNull(cache(RedisConstants.CacheName.JZ_CACHE).get("ACTIVE_REGIONS"));
        assertEquals("stale", cache(RedisConstants.CacheName.HOT_SERVE).get(REGION, String.class));
        verify(regionMapper, never()).update(any(), any());
    }

    @Test void scheduledRefreshRebuildsDiscoveryHomeAndHotCachesThroughServiceProxies() {
        seedRegionalCaches();
        when(regionMapper.selectList(any())).thenReturn(List.of(activeRegion(REGION)));
        when(serveMapper.findListByRegionId(REGION)).thenReturn(Collections.emptyList());
        List<ServeAggregationSimpleResDTO> fresh = List.of(new ServeAggregationSimpleResDTO());
        when(serveMapper.findServeListByRegionId(REGION)).thenReturn(fresh);

        job.activeRegionCacheSync();
        List<?> active = cache(RedisConstants.CacheName.JZ_CACHE).get("ACTIVE_REGIONS", List.class);
        assertNotNull(active);
        assertEquals(REGION, ((RegionSimpleResDTO) active.get(0)).getId());
        assertEquals(Collections.emptyList(), cache(RedisConstants.CacheName.SERVE_ICON).get(REGION).get());
        assertSame(fresh, cache(RedisConstants.CacheName.HOT_SERVE).get(REGION).get());
        assertEquals("keep", cache(RedisConstants.CacheName.HOT_SERVE).get(OTHER, String.class));

        // HTTP and task callers both benefit from the same service-level cache.
        regions.queryActiveRegionListCache();
        serves.firstPageServeList(REGION);
        serves.hotServeList(REGION);
        verify(regionMapper, times(1)).selectList(any());
        verify(serveMapper, times(1)).findListByRegionId(REGION);
        verify(serveMapper, times(1)).findServeListByRegionId(REGION);
    }

    @Test void refreshFailureIsReportedInsteadOfReturningSuccess() {
        when(regionMapper.selectList(any())).thenThrow(new IllegalStateException("database unavailable"));
        assertThrows(IllegalStateException.class, job::activeRegionCacheSync);
        verifyNoInteractions(serveMapper);
    }

    private void seedRegionalCaches() {
        cache(RedisConstants.CacheName.JZ_CACHE).put("ACTIVE_REGIONS", List.of());
        cache(RedisConstants.CacheName.SERVE_ICON).put(REGION, "stale");
        cache(RedisConstants.CacheName.HOT_SERVE).put(REGION, "stale");
        cache(RedisConstants.CacheName.HOT_SERVE).put(OTHER, "keep");
    }

    private Cache cache(String name) { return forever.getCache(name); }

    private static Region activeRegion(long id) {
        Region region = new Region();
        region.setId(id);
        region.setActiveStatus(2);
        return region;
    }
}
