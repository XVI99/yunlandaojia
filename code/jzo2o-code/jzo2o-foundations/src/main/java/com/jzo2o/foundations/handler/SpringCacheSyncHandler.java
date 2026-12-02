package com.jzo2o.foundations.handler;

import com.jzo2o.api.foundations.dto.response.RegionSimpleResDTO;
import com.jzo2o.foundations.constants.RedisConstants;
import com.jzo2o.foundations.service.IRegionService;
import com.jzo2o.foundations.service.IServeService;
import com.xxl.job.core.handler.annotation.XxlJob;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.cache.Cache;
import org.springframework.cache.CacheManager;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Objects;

/**
 * 首页缓存刷新。XXL-JOB 调度中心配置 activeRegionCacheSync，每日零点执行。
 * 通过注入的 Service 代理回源，使 Spring Cache 注解在后台任务中同样生效。
 */
@Slf4j
@Component
public class SpringCacheSyncHandler {
    private final CacheManager cacheManager;
    private final IRegionService regionService;
    private final IServeService serveService;

    public SpringCacheSyncHandler(
            @Qualifier(RedisConstants.CacheManager.FOREVER) CacheManager cacheManager,
            IRegionService regionService, IServeService serveService) {
        this.cacheManager = cacheManager;
        this.regionService = regionService;
        this.serveService = serveService;
    }

    @XxlJob("activeRegionCacheSync")
    public void activeRegionCacheSync() {
        log.info("开始刷新开通区域及首页服务缓存");
        cache(RedisConstants.CacheName.JZ_CACHE).evict("ACTIVE_REGIONS");
        List<RegionSimpleResDTO> regions = regionService.queryActiveRegionListCache();

        for (RegionSimpleResDTO region : regions) {
            Long id = region.getId();
            // 使用 Spring Cache 的名称与键删除，避免手工拼接 Redis 前缀。
            cache(RedisConstants.CacheName.SERVE_ICON).evict(id);
            cache(RedisConstants.CacheName.HOT_SERVE).evict(id);
            serveService.firstPageServeList(id);
            serveService.hotServeList(id);
        }
        log.info("首页缓存刷新完成，开通区域数：{}", regions.size());
    }

    private Cache cache(String name) {
        return Objects.requireNonNull(cacheManager.getCache(name), "未配置缓存：" + name);
    }
}
