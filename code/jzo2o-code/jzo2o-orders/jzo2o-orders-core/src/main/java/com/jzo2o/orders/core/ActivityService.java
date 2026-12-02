package com.jzo2o.orders.core;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Marketing contracts over the same durable receipts used by order reservation. */
@Service
public class ActivityService {
    @org.springframework.beans.factory.annotation.Autowired
    @org.springframework.beans.factory.annotation.Qualifier("catalogJdbc") private JdbcTemplate catalog;
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final CouponService coupons;
    ActivityService(JdbcTemplate db,TransactionTemplate tx,CouponService coupons){this.db=db;this.tx=tx;this.coupons=coupons;}
    static final String FROM=" FROM f_coupon_activity a JOIN f_activity_details d ON a.id=d.activity_id LEFT JOIN f_activity_rules r ON a.id=r.activity_id ";
    static final String STATUS="CASE WHEN a.status=4 OR a.enabled=0 THEN 4 WHEN d.expires_at<=NOW() THEN 3 WHEN d.starts_at>NOW() THEN 1 ELSE 2 END";
    static final String SELECT="SELECT a.*,d.name,d.discount_cents,d.threshold_cents,d.starts_at,d.expires_at,r.type,r.discount_rate,r.validity_days,"+STATUS+" AS effective_status";
    static void valid(boolean condition,String message){if(!condition)throw OrderService.reject(HttpStatus.BAD_REQUEST,message);}
    static boolean truth(Object value){return Boolean.TRUE.equals(value)||value instanceof Number&&((Number)value).intValue()!=0;}
    static String value(Map<String,?> q,String key){Object v=q.get(key);return v==null?"":v.toString().trim();}
    static int integer(Object v,int fallback){try{return v==null?fallback:new BigDecimal(v.toString()).intValueExact();}catch(Exception e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"请输入有效整数");}}
    static int page(Map<String,String> q,String key,int fallback){int n=integer(q.get(key),fallback);valid(n>0&&(key.equals("pageNo")||n<=100),"分页参数无效，每页最多100条");return n;}
    static Timestamp time(String s,Instant fallback){try{return Timestamp.from(s.isBlank()?fallback:LocalDateTime.parse(s.replace(' ','T')).atZone(ZoneId.of("Asia/Shanghai")).toInstant());}catch(Exception e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"时间格式应为 yyyy-MM-dd HH:mm:ss");}}
    static long amount(Object v,long fallback){try{return v==null?fallback:new BigDecimal(v.toString()).movePointRight(2).longValueExact();}catch(Exception e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"金额最多保留两位小数");}}
    static String uuid(String id){try{return UUID.fromString(id).toString();}catch(Exception e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"活动编号格式无效");}}

    public Map<String,Object> save(Map<String,Object> input){
        String name=value(input,"name");valid(!name.isBlank()&&name.length()<=20,"活动名称必填，且不超过20字");
        int total=integer(input.getOrDefault("totalNum",input.get("stockNum")),0),type=integer(input.get("type"),1),days=integer(input.get("validityDays"),7);
        valid(total>=0&&total<=100000,"发放数量应为0至100000，0表示不限量");valid(type==1||type==2,"优惠券类型无效");valid(days>=1&&days<=1440,"使用期限应为1至1440天");
        long discount=amount(input.get("discountAmount"),0),threshold=amount(input.get("amountCondition"),0);
        valid(threshold>=0&&threshold<=100000000L,"满额限制无效");valid(type!=1||discount>0&&discount<=100000000L,"抵扣金额应大于0，且不超过100万元");
        BigDecimal rate;
        try{rate=new BigDecimal(Objects.toString(input.get("discountRate"),"10"));}catch(Exception e){throw OrderService.reject(HttpStatus.BAD_REQUEST,"折扣率无效");}
        valid(type!=2||rate.signum()>0&&rate.compareTo(BigDecimal.TEN)<0&&rate.scale()<=2,"折扣应大于0且小于10，例如8表示8折");
        if(type==1)rate=BigDecimal.TEN;
        Instant now=db.queryForObject("SELECT CURRENT_TIMESTAMP(6)",Timestamp.class).toInstant();
        Timestamp start=time(value(input,"distributeStartTime").isEmpty()?value(input,"startTime"):value(input,"distributeStartTime"),now.minusSeconds(1));
        Timestamp end=time(value(input,"distributeEndTime").isEmpty()?value(input,"endTime"):value(input,"distributeEndTime"),now.plusSeconds(604800));
        valid(end.after(start)&&end.toInstant().isAfter(now),"结束时间必须晚于开始时间和当前时间");
        String previous=value(input,"id"),id=previous.isEmpty()?UUID.randomUUID().toString():uuid(previous);
        BigDecimal finalRate=rate;
        tx.executeWithoutResult(t->{
            if(previous.isEmpty())db.update("INSERT INTO f_coupon_activity(id,stock,remaining,enabled,status) VALUES(?,?,?,0,1)",id,total,total);
            else{
                Map<String,Object> old=lock(id);
                BusinessService.require(((Number)old.get("status")).intValue()==1&&Boolean.TRUE.equals(old.get("enabled")),"只有待生效活动可以编辑");
                BusinessService.require(db.queryForObject("SELECT COUNT(*) FROM f_activity_details WHERE activity_id=? AND starts_at>NOW()",Integer.class,id)==1,"已开始的活动不能编辑");
                BusinessService.require(db.queryForObject("SELECT COUNT(*) FROM f_coupon_claim WHERE activity_id=?",Integer.class,id)==0,"已领取的活动不能编辑");
            }
            // Pending activities cannot admit claims. A rollback may leave an unreachable Redis key,
            // but never exposes an activity with partial rules or a missing stock counter.
            coupons.resetStock(id,total);
            db.update("UPDATE f_coupon_activity SET stock=?,remaining=?,enabled=1,status=1,updated_at=NOW(6) WHERE id=?",total,total,id);
            db.update("INSERT INTO f_activity_details(activity_id,name,discount_cents,threshold_cents,starts_at,expires_at) VALUES(?,?,?,?,?,?) ON DUPLICATE KEY UPDATE name=VALUES(name),discount_cents=VALUES(discount_cents),threshold_cents=VALUES(threshold_cents),starts_at=VALUES(starts_at),expires_at=VALUES(expires_at)",id,name,discount,threshold,start,end);
            db.update("INSERT INTO f_activity_rules(activity_id,type,discount_rate,validity_days) VALUES(?,?,?,?) ON DUPLICATE KEY UPDATE type=VALUES(type),discount_rate=VALUES(discount_rate),validity_days=VALUES(validity_days)",id,type,finalRate,days);
        });
        return Map.of("id",id);
    }
    Map<String,Object> lock(String id){List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_coupon_activity WHERE id=? FOR UPDATE",uuid(id));if(rows.isEmpty())throw OrderService.reject(HttpStatus.NOT_FOUND,"活动不存在");return rows.get(0);}

    public Object page(CourseIdentity.Identity actor,Map<String,String> q){
        List<Object> args=new ArrayList<>();StringBuilder where=new StringBuilder(" WHERE 1=1");
        if(actor.type!=4){
            int tab=integer(q.get("tabType"),1);valid(tab==1||tab==2,"活动标签无效");
            where.append(" AND ("+STATUS+")=?");args.add(tab==1?2:1);
        }
        for(String k:List.of("id","name","status","type"))if(!value(q,k).isEmpty()){
            if(k.equals("id")){where.append(" AND a.id=?");args.add(value(q,k));}
            if(k.equals("name")){where.append(" AND LOCATE(?,d.name)>0");args.add(value(q,k));}
            if(k.equals("status")){int s=integer(q.get(k),0);valid(s>=1&&s<=4,"活动状态无效");where.append(" AND ("+STATUS+")=?");args.add(s);}
            if(k.equals("type")){int type=integer(q.get(k),0);valid(type==1||type==2,"优惠券类型无效");where.append(" AND COALESCE(r.type,1)=?");args.add(type);}
        }
        int p=page(q,"pageNo",1),size=page(q,"pageSize",10);
        long total=db.queryForObject("SELECT COUNT(*)"+FROM+where,Long.class,args.toArray());
        List<Object> paged=new ArrayList<>(args);paged.add(size);paged.add(((long)p-1)*size);
        List<Map<String,Object>> rows=db.queryForList(SELECT+FROM+where+sort(q,false)+" LIMIT ? OFFSET ?",paged.toArray());
        List<Map<String,Object>> result=views(rows);
        if(actor.type!=4)return result;
        return Map.of("list",result,"total",total,"pages",(total+size-1)/size,"pageNo",p,"pageSize",size);
    }
    static String sort(Map<String,String> q,boolean claims){
        Map<String,String> allowed=claims?Map.of("createTime","c.created_at","updateTime","c.updated_at","useTime","c.use_time","id","c.user_id","status","c.status","ordersId","u.order_id"):
                Map.of("createTime","a.created_at","updateTime","a.updated_at","id","a.id","name","d.name","type","r.type","status","effective_status","distributeStartTime","d.starts_at","totalNum","a.stock");
        List<String> sorts=new ArrayList<>();for(int i=1;i<=2;i++){String key=value(q,"orderBy"+i);if(!key.isEmpty()){valid(allowed.containsKey(key),"不支持的排序字段");String asc=value(q,"isAsc"+i);valid(asc.isEmpty()||asc.equals("true")||asc.equals("false"),"排序方向无效");sorts.add(allowed.get(key)+(asc.equals("true")?" ASC":" DESC"));}}
        sorts.add(claims?"c.created_at DESC,c.user_id DESC":"a.created_at DESC,a.id DESC");return " ORDER BY "+String.join(",",sorts);
    }
    List<Map<String,Object>> views(List<Map<String,Object>> rows){
        Map<String,Long> received=new HashMap<>(),used=new HashMap<>();
        if(!rows.isEmpty()){
            Object[] ids=rows.stream().map(r->r.get("id")).toArray();String placeholders=String.join(",",Collections.nCopies(ids.length,"?"));
            for(Map<String,Object> n:db.queryForList("SELECT activity_id,COUNT(*) AS n FROM f_coupon_claim WHERE activity_id IN ("+placeholders+") GROUP BY activity_id",ids))received.put(n.get("activity_id").toString(),((Number)n.get("n")).longValue());
            for(Map<String,Object> n:db.queryForList("SELECT activity_id,COUNT(*) AS n FROM f_coupon_usage WHERE status='USED' AND activity_id IN ("+placeholders+") GROUP BY activity_id",ids))used.put(n.get("activity_id").toString(),((Number)n.get("n")).longValue());
        }
        List<Map<String,Object>> result=new ArrayList<>();for(Map<String,Object> row:rows){
            String id=row.get("id").toString();Map<String,Object> v=new LinkedHashMap<>();v.put("id",id);v.put("name",row.get("name"));v.put("activityName",row.get("name"));
            v.put("totalNum",row.get("stock"));v.put("stockNum",row.get("remaining"));v.put("surplusStock",row.get("remaining"));v.put("remainNum",BusinessService.number(row.get("stock"))==0?null:row.get("remaining"));
            v.put("receiveNum",received.getOrDefault(id,0L));v.put("receivedNum",received.getOrDefault(id,0L));v.put("writeOffNum",used.getOrDefault(id,0L));
            v.put("discountAmount",BusinessService.money(row.get("discount_cents")));v.put("amountCondition",BusinessService.money(row.get("threshold_cents")));
            v.put("distributeStartTime",BusinessService.date(row.get("starts_at")));v.put("distributeEndTime",BusinessService.date(row.get("expires_at")));
            v.put("createTime",BusinessService.date(row.get("created_at")));v.put("updateTime",BusinessService.date(row.get("updated_at")));
            v.put("status",row.get("effective_status"));v.put("type",row.get("type")==null?1:row.get("type"));v.put("discountRate",row.get("discount_rate")==null?10:row.get("discount_rate"));v.put("validityDays",row.get("validity_days")==null?7:row.get("validity_days"));result.add(v);
        }return result;
    }
    public Map<String,Object> detail(String id){List<Map<String,Object>> rows=db.queryForList(SELECT+FROM+" WHERE a.id=?",uuid(id));if(rows.isEmpty())throw OrderService.reject(HttpStatus.NOT_FOUND,"活动不存在");return views(rows).get(0);}
    public Object revoke(String id){
        return tx.execute(t->{Map<String,Object> a=lock(id);Map<String,Object> d=detail(id);int s=((Number)d.get("status")).intValue();BusinessService.require(s==1||s==2,"仅待生效或进行中的活动允许撤销");
            BusinessService.require(db.update("UPDATE f_coupon_activity SET status=4,enabled=0,updated_at=NOW(6) WHERE id=? AND status IN (1,2)",id)==1,"活动状态已变化");
            db.update("UPDATE f_coupon_claim SET status=4,updated_at=NOW(6) WHERE activity_id=? AND status=1",id);
            return Map.of("revoked",true);});
    }
    public Object claims(Map<String,String> q){
        String id=uuid(value(q,"activityId"));detail(id);int p=page(q,"pageNo",1),size=page(q,"pageSize",10);
        long total=db.queryForObject("SELECT COUNT(*) FROM f_coupon_claim WHERE activity_id=?",Long.class,id);
        List<Map<String,Object>> rows=db.queryForList("SELECT c.*,v.expires_at,u.status AS usage_status,u.order_id,d.name,d.discount_cents,d.threshold_cents,r.type,r.discount_rate FROM f_coupon_claim c LEFT JOIN f_coupon_validity v ON v.activity_id=c.activity_id AND v.user_id=c.user_id LEFT JOIN f_coupon_usage u ON u.activity_id=c.activity_id AND u.user_id=c.user_id JOIN f_activity_details d ON d.activity_id=c.activity_id LEFT JOIN f_activity_rules r ON r.activity_id=c.activity_id WHERE c.activity_id=?"+sort(q,true)+" LIMIT ? OFFSET ?",id,size,((long)p-1)*size);
        Map<Long,Map<String,Object>> profiles=new HashMap<>();
        if(!rows.isEmpty()){
            Object[] users=rows.stream().map(r->r.get("user_id")).distinct().toArray();
            for(Map<String,Object> user:catalog.queryForList("SELECT id,nickname,phone FROM `jzo2o-customer`.common_user WHERE is_deleted=0 AND id IN ("+String.join(",",Collections.nCopies(users.length,"?"))+")",users))profiles.put(((Number)user.get("id")).longValue(),user);
        }
        List<Map<String,Object>> result=new ArrayList<>();for(Map<String,Object> r:rows){
            Map<String,Object> v=new LinkedHashMap<>();v.put("id",id+":"+r.get("user_id"));v.put("activityId",id);v.put("userId",r.get("user_id"));v.put("userName",r.get("user_name"));v.put("userPhone",r.get("user_phone"));v.put("name",r.get("name"));
            Map<String,Object> profile=profiles.get(((Number)r.get("user_id")).longValue());if(profile!=null){v.put("userName",profile.get("nickname"));v.put("userPhone",profile.get("phone"));}
            v.put("type",r.get("type")==null?1:r.get("type"));v.put("discountRate",r.get("discount_rate"));v.put("discountAmount",BusinessService.money(r.get("discount_cents")));v.put("amountCondition",BusinessService.money(r.get("threshold_cents")));
            v.put("createTime",BusinessService.date(r.get("created_at")));v.put("updateTime",BusinessService.date(r.get("updated_at")));v.put("validityTime",BusinessService.date(r.get("expires_at")));v.put("useTime",BusinessService.date(r.get("use_time")));v.put("status",r.get("status"));v.put("ordersId",Set.of("USED","RESERVED").contains(Objects.toString(r.get("usage_status"),""))?r.get("order_id"):null);result.add(v);
        }return Map.of("list",result,"total",total,"pages",(total+size-1)/size,"pageNo",p,"pageSize",size);
    }
    public void updateStatus(){
        db.update("UPDATE f_coupon_activity a JOIN f_activity_details d ON d.activity_id=a.id SET a.status=2,a.updated_at=NOW(6) WHERE a.status=1 AND a.enabled=1 AND d.starts_at<=NOW() AND d.expires_at>NOW()");
        db.update("UPDATE f_coupon_activity a JOIN f_activity_details d ON d.activity_id=a.id SET a.status=3,a.updated_at=NOW(6) WHERE a.status IN (1,2) AND d.expires_at<=NOW()");
    }
    public void expireCoupons(){db.update("UPDATE f_coupon_claim c JOIN f_coupon_validity v ON v.activity_id=c.activity_id AND v.user_id=c.user_id SET c.status=3,c.updated_at=NOW(6) WHERE c.status=1 AND v.expires_at<=NOW()");}
    public List<Map<String,Object>> mine(CourseIdentity.Identity actor,Long total,Map<String,String> q){
        int status=integer(q.get("status"),1);valid(status>=1&&status<=4,"优惠券状态无效");
        List<Map<String,Object>> result=new ArrayList<>();
        for(Map<String,Object> r:db.queryForList("SELECT c.activity_id,c.status,c.use_time,c.created_at,d.name,d.discount_cents,d.threshold_cents,v.expires_at,(v.expires_at<=NOW()) AS is_expired,a.enabled,a.status AS activity_status,r.type,r.discount_rate,u.status AS usage_status FROM f_coupon_claim c JOIN f_coupon_activity a ON a.id=c.activity_id JOIN f_activity_details d ON d.activity_id=c.activity_id JOIN f_coupon_validity v ON v.activity_id=c.activity_id AND v.user_id=c.user_id LEFT JOIN f_activity_rules r ON r.activity_id=c.activity_id LEFT JOIN f_coupon_usage u ON u.activity_id=c.activity_id AND u.user_id=c.user_id WHERE c.user_id=? ORDER BY c.activity_id DESC",actor.id)){
            int s="USED".equals(r.get("usage_status"))?2:!Boolean.TRUE.equals(r.get("enabled"))||BusinessService.number(r.get("activity_status"))==4?4:truth(r.get("is_expired"))?3:((Number)r.get("status")).intValue();
            if(s!=status||s==1&&"RESERVED".equals(r.get("usage_status"))||total!=null&&total<BusinessService.number(r.get("threshold_cents")))continue;
            String id=r.get("activity_id").toString();if(!value(q,"lastId").isEmpty()&&id.compareTo(value(q,"lastId"))>=0)continue;
            long discount=BusinessService.number(r.get("discount_cents"));
            if(total!=null){
                valid(total>=0,"订单金额不能为负数");
                if(BusinessService.number(r.get("type"))==2)discount=total-BigDecimal.valueOf(total).multiply(new BigDecimal(r.get("discount_rate").toString())).divide(BigDecimal.TEN,0,java.math.RoundingMode.HALF_UP).longValueExact();
                discount=Math.min(total,discount);
            }
            Map<String,Object> v=new LinkedHashMap<>();v.put("id",id);v.put("activityId",id);v.put("name",r.get("name"));v.put("discountAmount",BusinessService.money(discount));v.put("amountCondition",BusinessService.money(r.get("threshold_cents")));v.put("validityTime",BusinessService.date(r.get("expires_at")));v.put("status",s);v.put("type",r.get("type")==null?1:r.get("type"));v.put("discountRate",r.get("discount_rate")==null?10:r.get("discount_rate"));result.add(v);
            if(total==null&&result.size()==10)break;
        }return result;
    }
}
