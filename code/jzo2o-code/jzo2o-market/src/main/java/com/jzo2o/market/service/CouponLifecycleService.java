package com.jzo2o.market.service;

import com.baomidou.mybatisplus.core.toolkit.IdWorker;
import com.jzo2o.api.market.dto.request.*;
import com.jzo2o.api.market.dto.response.*;
import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.common.utils.BeanUtils;
import com.jzo2o.market.model.domain.Coupon;
import com.jzo2o.market.model.dto.response.CouponInfoResDTO;
import com.jzo2o.market.utils.CouponUtils;
import com.jzo2o.mvc.utils.UserContext;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.jdbc.core.BeanPropertyRowMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** The canonical owner of coupon reads, write-off and return. All writes share one local branch. */
@Service
public class CouponLifecycleService {
    private final JdbcTemplate db;
    private static final String EFFECTIVE="CASE WHEN c.status=2 OR r.status='USED' THEN 2 "
            +"WHEN a.status=4 OR a.is_deleted=1 OR c.status=4 THEN 4 "
            +"WHEN c.validity_time<=NOW() OR c.status=3 THEN 3 ELSE 1 END";
    private static final String FROM=" FROM coupon c JOIN activity a ON a.id=c.activity_id "
            +"LEFT JOIN coupon_reservation r ON r.coupon_id=c.id ";
    private static final BeanPropertyRowMapper<Coupon> MAPPER=new BeanPropertyRowMapper<>(Coupon.class);
    public CouponLifecycleService(JdbcTemplate db){this.db=db;}
    private static void require(boolean good,int code,String message){if(!good)throw new CommonException(code,message);}
    private static long user(){Long id=UserContext.currentUserId();require(id!=null&&id>0,403,"需要有效的用户身份");return id;}
    private static long number(Object value){return value==null?0:Long.parseLong(value.toString());}
    private static void amount(BigDecimal total){
        require(total!=null&&total.signum()>0&&total.scale()<=2&&total.precision()<=12,400,"订单金额必须为正数，最多两位小数");
    }
    private static void order(String id){
        require(id!=null&&id.matches("[1-9][0-9]{0,18}"),400,"订单编号无效");
        try { require(Long.parseLong(id)>0,400,"订单编号无效"); }
        catch(NumberFormatException invalid) { throw new CommonException(400,"订单编号无效"); }
    }
    public List<CouponInfoResDTO> mine(Long last,long actor,Integer status){
        require(actor==user(),403,"不能读取其他用户的优惠券");
        require(status!=null&&status>=1&&status<=4,400,"优惠券状态无效");
        String where="WHERE c.user_id=? AND c.is_deleted=0 AND ("+EFFECTIVE+")=?";
        List<Object> args=new ArrayList<>(Arrays.asList(actor,status));
        if(status==1)where+=" AND (r.status IS NULL OR r.status='RELEASED')";
        if(last!=null){
            require(last>0,400,"分页游标无效");
            List<Map<String,Object>> cursor=db.queryForList("SELECT id,create_time FROM coupon WHERE id=? AND user_id=? AND is_deleted=0",last,actor);
            require(!cursor.isEmpty(),400,"分页游标不属于当前用户");
            where+=" AND (c.create_time<? OR (c.create_time=? AND c.id<?))";
            Object created=cursor.get(0).get("create_time");args.add(created);args.add(created);args.add(last);
        }
        List<Coupon> coupons=db.query("SELECT c.id,c.name,c.user_id,c.activity_id,c.type,c.discount_rate,c.discount_amount,"
                +"c.amount_condition,c.validity_time,c.use_time,c.orders_id,c.create_time,c.update_time,("+EFFECTIVE+") AS status"
                +FROM+where+" ORDER BY c.create_time DESC,c.id DESC LIMIT 10",MAPPER,args.toArray());
        List<CouponInfoResDTO> result=new ArrayList<>();
        for(Coupon coupon:coupons){
            CouponInfoResDTO dto=BeanUtils.copyBean(coupon,CouponInfoResDTO.class);
            if(coupon.getDiscountRate()!=null)dto.setDiscountRate(BigDecimal.valueOf(coupon.getDiscountRate(),1));
            result.add(dto);
        }
        return result;
    }
    public List<AvailableCouponsResDTO> available(BigDecimal total){
        amount(total);
        List<Coupon> coupons=db.query("SELECT c.*"+FROM+" WHERE c.user_id=? AND c.is_deleted=0 "
                +"AND a.is_deleted=0 AND a.status<>4 AND c.status=1 AND c.validity_time>NOW() "
                +"AND c.amount_condition<=? AND (r.status IS NULL OR r.status='RELEASED')",MAPPER,user(),total);
        List<AvailableCouponsResDTO> result=new ArrayList<>();
        for(Coupon coupon:coupons){
            BigDecimal discount=CouponUtils.calDiscountAmount(coupon,total);
            if(discount.signum()<=0||discount.compareTo(total)>=0)continue;
            AvailableCouponsResDTO dto=BeanUtils.copyBean(coupon,AvailableCouponsResDTO.class);
            dto.setDiscountAmount(discount);
            if(coupon.getDiscountRate()!=null)dto.setDiscountRate(BigDecimal.valueOf(coupon.getDiscountRate(),1));
            result.add(dto);
        }
        result.sort(Comparator.comparing(AvailableCouponsResDTO::getDiscountAmount).reversed()
                .thenComparing(AvailableCouponsResDTO::getId));
        return result;
    }
    @Transactional(rollbackFor=Exception.class)
    public CouponUseResDTO use(CouponUseReqDTO request){
        require(request!=null&&request.getId()!=null&&request.getId()>0,400,"优惠券编号无效");
        amount(request.getTotalAmount());order(request.getOrdersId());long actor=user();
        List<Long> activityIds=db.queryForList("SELECT activity_id FROM coupon WHERE id=? AND user_id=? AND is_deleted=0",Long.class,request.getId(),actor);
        require(!activityIds.isEmpty(),409,"优惠券不存在或不属于当前用户");
        // Keep the same activity -> coupon -> reservation lock order as revocation and old orders.
        Map<String,Object> activity=db.queryForMap("SELECT * FROM activity WHERE id=? FOR UPDATE",activityIds.get(0));
        Coupon coupon=db.queryForObject("SELECT * FROM coupon WHERE id=? FOR UPDATE",MAPPER,request.getId());
        List<Map<String,Object>> reservations=db.queryForList("SELECT * FROM coupon_reservation WHERE coupon_id=? FOR UPDATE",request.getId());
        if(coupon.getStatus()==2&&request.getOrdersId().equals(coupon.getOrdersId())){
            require(!reservations.isEmpty()&&"USED".equals(reservations.get(0).get("status")),409,"优惠券核销凭据不完整");
            Map<String,Object> old=reservations.get(0);
            require(old.get("total_cents")!=null&&number(old.get("total_cents"))==request.getTotalAmount().movePointRight(2).longValueExact(),409,"同一订单不能改变核销金额");
            return response(BigDecimal.valueOf(number(old.get("discount_cents")),2));
        }
        require(number(activity.get("is_deleted"))==0&&number(activity.get("status"))!=4&&coupon.getStatus()==1,409,"优惠券已使用、过期或已作废");
        require(db.queryForObject("SELECT COUNT(*) FROM coupon WHERE id=? AND validity_time>NOW()",Integer.class,coupon.getId())==1,409,"优惠券已过期");
        BigDecimal discount=CouponUtils.calDiscountAmount(coupon,request.getTotalAmount());
        require(request.getTotalAmount().compareTo(coupon.getAmountCondition())>=0&&discount.signum()>0&&discount.compareTo(request.getTotalAmount())<0,409,"订单金额不满足优惠券使用条件");
        if(!reservations.isEmpty()){
            Map<String,Object> old=reservations.get(0);
            require("RELEASED".equals(old.get("status"))&&!request.getOrdersId().equals(old.get("order_id")),409,"优惠券已被订单占用或使用");
            require(db.update("UPDATE coupon_reservation SET order_id=?,status='USED',discount_cents=?,total_cents=?,updated_at=NOW() WHERE coupon_id=? AND status='RELEASED'",
                    request.getOrdersId(),discount.movePointRight(2).longValueExact(),request.getTotalAmount().movePointRight(2).longValueExact(),coupon.getId())==1,409,"优惠券状态已改变");
        }else db.update("INSERT INTO coupon_reservation(coupon_id,activity_id,user_id,order_id,status,discount_cents,total_cents,created_at,updated_at) VALUES(?,?,?,?,'USED',?,?,NOW(),NOW())",
                coupon.getId(),coupon.getActivityId(),actor,request.getOrdersId(),discount.movePointRight(2).longValueExact(),request.getTotalAmount().movePointRight(2).longValueExact());
        require(db.update("UPDATE coupon SET status=2,use_time=NOW(),orders_id=?,update_time=NOW() WHERE id=? AND status=1",request.getOrdersId(),coupon.getId())==1,409,"优惠券状态已改变");
        db.update("INSERT INTO coupon_write_off(id,coupon_id,user_id,orders_id,activity_id,write_off_time,write_off_man_phone,write_off_man_name) VALUES(?,?,?,?,?,NOW(),?,?)",
                IdWorker.getId(),coupon.getId(),actor,request.getOrdersId(),coupon.getActivityId(),coupon.getUserPhone(),coupon.getUserName());
        return response(discount);
    }
    private static CouponUseResDTO response(BigDecimal discount){CouponUseResDTO result=new CouponUseResDTO();result.setDiscountAmount(discount);return result;}
    @Transactional(rollbackFor=Exception.class)
    public void useBack(CouponUseBackReqDTO request){
        require(request!=null,400,"退券请求不能为空");order(request.getOrdersId());long actor=user();
        require(request.getUserId()==null||request.getUserId()==actor,403,"退券用户与调用身份不一致");
        List<Map<String,Object>> receipts=db.queryForList("SELECT * FROM coupon_write_off WHERE orders_id=? AND user_id=?",request.getOrdersId(),actor);
        if(receipts.isEmpty())return; // A retry must not return a coupon now used by another order.
        Map<String,Object> first=receipts.get(0);
        Map<String,Object> activity=db.queryForMap("SELECT * FROM activity WHERE id=? FOR UPDATE",first.get("activity_id"));
        Map<String,Object> coupon=db.queryForMap("SELECT * FROM coupon WHERE id=? FOR UPDATE",first.get("coupon_id"));
        receipts=db.queryForList("SELECT * FROM coupon_write_off WHERE orders_id=? AND user_id=? FOR UPDATE",request.getOrdersId(),actor);
        if(receipts.isEmpty())return;
        require(request.getOrdersId().equals(coupon.get("orders_id"))&&number(coupon.get("status"))==2,409,"优惠券核销状态异常");
        db.update("INSERT INTO coupon_use_back(id,coupon_id,user_id,use_back_time,write_off_time) VALUES(?,?,?,NOW(),?)",
                IdWorker.getId(),coupon.get("id"),actor,receipts.get(0).get("write_off_time"));
        int restored=number(activity.get("status"))==4||number(activity.get("is_deleted"))==1?4:
                db.queryForObject("SELECT CASE WHEN validity_time<=NOW() THEN 3 ELSE 1 END FROM coupon WHERE id=?",Integer.class,coupon.get("id"));
        require(db.update("UPDATE coupon SET status=?,orders_id=NULL,use_time=NULL,update_time=NOW() WHERE id=? AND orders_id=? AND status=2",
                restored,coupon.get("id"),request.getOrdersId())==1,409,"优惠券退回失败");
        db.update("UPDATE coupon_reservation SET status='RELEASED',updated_at=NOW() WHERE coupon_id=? AND order_id=?",coupon.get("id"),request.getOrdersId());
        db.update("DELETE FROM coupon_write_off WHERE orders_id=? AND user_id=?",request.getOrdersId(),actor);
    }
}
