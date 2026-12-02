package com.jzo2o.foundations.service;

import com.jzo2o.foundations.constants.RedisConstants;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.cache.Cache;
import org.springframework.cache.CacheManager;
import org.springframework.context.event.EventListener;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.*;

/** Course search projection: local serve_sync is committed with the catalog change; Canal relays its binlog. */
@Service
public class CatalogSearchProjection {
    private static final Logger log = LoggerFactory.getLogger(CatalogSearchProjection.class);
    private final JdbcTemplate db;
    private final CacheManager caches;
    private final TransactionTemplate transactions;

    public CatalogSearchProjection(JdbcTemplate db,
            @Qualifier(RedisConstants.CacheManager.FOREVER) CacheManager caches,
            PlatformTransactionManager manager) {
        this.db = db; this.caches = caches;
        this.transactions = new TransactionTemplate(manager);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void refresh(long serveId) {
        write(serveId);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void refreshItem(long itemId) {
        for (Long id : db.queryForList("SELECT id FROM serve WHERE serve_item_id=? ORDER BY id", Long.class, itemId)) write(id);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void refreshType(long typeId) {
        for (Long id : db.queryForList("SELECT s.id FROM serve s JOIN serve_item i ON i.id=s.serve_item_id WHERE i.serve_type_id=? ORDER BY s.id", Long.class, typeId)) write(id);
    }

    private void write(long id) {
        List<Map<String,Object>> rows = db.queryForList(
            "SELECT s.id,s.region_id,s.city_code,s.price,s.sale_status,s.is_hot,s.hot_time_stamp," +
            "i.id AS item_id,i.name,i.img,i.serve_item_icon,i.unit,i.detail_img,i.sort_num AS item_sort," +
            "i.active_status AS item_active,t.id AS type_id,t.name AS type_name,t.img AS type_img," +
            "t.serve_type_icon,t.sort_num AS type_sort,t.active_status AS type_active,r.active_status AS region_active " +
            "FROM serve s JOIN serve_item i ON i.id=s.serve_item_id JOIN serve_type t ON t.id=i.serve_type_id " +
            "JOIN region r ON r.id=s.region_id WHERE s.id=? FOR UPDATE", id);
        if (rows.isEmpty()) { db.update("DELETE FROM serve_sync WHERE id=?",id); return; }
        Map<String,Object> row=rows.get(0);
        boolean visible=enabled(row.get("sale_status"))&&enabled(row.get("item_active"))&&enabled(row.get("type_active"));
        if(!visible)db.update("DELETE FROM serve_sync WHERE id=?",id);
        else db.update("INSERT INTO serve_sync(id,serve_item_name,serve_type_id,serve_item_id,city_code,price,is_hot,hot_time_stamp,serve_item_sort_num,serve_type_sort_num,serve_type_name,serve_type_img,serve_type_icon,unit,detail_img,serve_item_img,serve_item_icon) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE serve_item_name=VALUES(serve_item_name),serve_type_id=VALUES(serve_type_id),serve_item_id=VALUES(serve_item_id),city_code=VALUES(city_code),price=VALUES(price),is_hot=VALUES(is_hot),hot_time_stamp=VALUES(hot_time_stamp),serve_item_sort_num=VALUES(serve_item_sort_num),serve_type_sort_num=VALUES(serve_type_sort_num),serve_type_name=VALUES(serve_type_name),serve_type_img=VALUES(serve_type_img),serve_type_icon=VALUES(serve_type_icon),unit=VALUES(unit),detail_img=VALUES(detail_img),serve_item_img=VALUES(serve_item_img),serve_item_icon=VALUES(serve_item_icon)",
            id,row.get("name"),row.get("type_id"),row.get("item_id"),row.get("city_code"),row.get("price"),row.get("is_hot"),row.get("hot_time_stamp"),row.get("item_sort"),row.get("type_sort"),row.get("type_name"),row.get("type_img"),row.get("serve_type_icon"),row.get("unit"),row.get("detail_img"),row.get("img"),row.get("serve_item_icon"));
        long regionId = ((Number) row.get("region_id")).longValue();
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCommit() {
                try {
                    for (String name : List.of(RedisConstants.CacheName.SERVE_ICON,
                            RedisConstants.CacheName.HOT_SERVE, RedisConstants.CacheName.SERVE_TYPE)) {
                        Cache cache = caches.getCache(name);
                        // 已在提交回调中；普通 evict 会被 transactionAware 再次延迟，错过本次提交。
                        if (cache != null) cache.evictIfPresent(regionId);
                    }
                } catch (RuntimeException e) {
                    // MySQL 已提交，不能将缓存故障误报为数据库回滚。后台刷新可继续修复缓存。
                    log.error("服务变更已提交，但区域缓存清理失败，regionId={}", regionId, e);
                }
            }
        });
    }

    private static boolean enabled(Object value) { return value instanceof Number && ((Number)value).intValue()==2; }

    /** 部署时补齐存量搜索资料；每项独立事务，正常修改由业务事务直接驱动。 */
    @EventListener(ApplicationReadyEvent.class)
    public void initialize() {
        for (Long id : db.queryForList("SELECT id FROM serve ORDER BY id", Long.class)) {
            transactions.executeWithoutResult(status -> write(id));
        }
    }
}
