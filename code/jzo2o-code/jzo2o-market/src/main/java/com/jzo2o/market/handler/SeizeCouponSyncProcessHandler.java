package com.jzo2o.market.handler;

import com.baomidou.mybatisplus.core.toolkit.IdWorker;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/** One transaction per accepted user: receipt, stock and validity commit together. */
@Component("COUPON:SEIZE:SYNC")
public class SeizeCouponSyncProcessHandler implements com.jzo2o.redis.handler.SyncProcessHandler<Object> {
    private final JdbcTemplate db;
    private final com.jzo2o.api.customer.CommonUserApi users;
    public SeizeCouponSyncProcessHandler(JdbcTemplate db,com.jzo2o.api.customer.CommonUserApi users){this.db=db;this.users=users;}
    @Override public void batchProcess(List<com.jzo2o.redis.model.SyncMessage<Object>> data){throw new UnsupportedOperationException("抢券结果逐条提交事务");}
    @Override @Transactional(rollbackFor=Exception.class)
    public void singleProcess(com.jzo2o.redis.model.SyncMessage<Object> message){
        String[] key=message.getKey().split(":");
        if(key.length!=2)throw new IllegalArgumentException("同步记录编号无效");
        long activity=Long.parseLong(key[0]),user=Long.parseLong(key[1]);
        if(!Long.toString(activity).equals(message.getValue().toString()))throw new IllegalArgumentException("同步活动编号不匹配");
        singleProcess(activity,user);
    }
    @Transactional(rollbackFor=Exception.class)
    public void singleProcess(long activity,long user){
        Map<String,Object> a=db.queryForMap("SELECT * FROM activity WHERE id=? AND is_deleted=0 FOR UPDATE",activity);
        if(db.queryForObject("SELECT COUNT(*) FROM coupon WHERE activity_id=? AND user_id=?",Integer.class,activity,user)>0)return;
        com.jzo2o.api.customer.dto.response.CommonUserResDTO profile=users.findById(user);
        if(profile==null||profile.getId()==null||profile.getId()!=user)throw new IllegalStateException("领取用户不存在");
        long couponId=IdWorker.getId();
        db.update("INSERT INTO coupon_claim_receipt(activity_id,user_id,coupon_id) VALUES(?,?,?)",activity,user,couponId);
        db.update("INSERT INTO coupon(id,name,user_id,user_name,user_phone,activity_id,type,discount_rate,discount_amount,amount_condition,validity_time,status,create_time,update_time,is_deleted) VALUES(?,?,?,?,?,?,?,?,?,?,DATE_ADD(NOW(),INTERVAL ? DAY),?,NOW(),NOW(),0)",
            couponId,a.get("name"),user,profile.getNickname(),profile.getPhone(),activity,
            a.get("type"),a.get("discount_rate"),a.get("discount_amount"),a.get("amount_condition"),a.get("validity_days")==null?7:a.get("validity_days"),
            ((Number)a.get("status")).intValue()==4?4:1);
        if(db.update("UPDATE activity SET stock_num=CASE WHEN total_num=0 THEN 0 ELSE stock_num-1 END,update_time=NOW() WHERE id=? AND (total_num=0 OR stock_num>0)",activity)!=1)
            throw new IllegalStateException("数据库库存不足");
    }
}
