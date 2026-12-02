package com.jzo2o.orders.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class DispatchService {
    private static final org.slf4j.Logger log=org.slf4j.LoggerFactory.getLogger(DispatchService.class);
    private final JdbcTemplate db,catalog;private final BusinessService business;private final OrderService orders;private final ObjectMapper json;private final TransactionTemplate tx;
    private final RegionPolicyService policies;
    DispatchService(JdbcTemplate db,@Qualifier("catalogJdbc")JdbcTemplate catalog,BusinessService business,OrderService orders,ObjectMapper json,TransactionTemplate tx,RegionPolicyService policies){this.db=db;this.catalog=catalog;this.business=business;this.orders=orders;this.json=json;this.tx=tx;this.policies=policies;}
    public static double distance(double lon1,double lat1,double lon2,double lat2){double a=Math.pow(Math.sin(Math.toRadians(lat2-lat1)/2),2)+Math.cos(Math.toRadians(lat1))*Math.cos(Math.toRadians(lat2))*Math.pow(Math.sin(Math.toRadians(lon2-lon1)/2),2);return 6371*2*Math.asin(Math.min(1,Math.sqrt(a)));}
    public Object saveProfile(long id,int type,Map<String,Object> p){
        RegionPolicyService.Policy policy=policies.forCity(Objects.toString(p.get("cityCode"),""));
        double lon=Double.parseDouble(p.get("lon").toString()),lat=Double.parseDouble(p.get("lat").toString()),radius=Double.parseDouble(p.getOrDefault("radiusKm",policy.radius(type)).toString());int capacity=Integer.parseInt(p.getOrDefault("capacity",policy.capacity(type)).toString());
        BusinessService.require((type==2||type==3)&&lon>=-180&&lon<=180&&lat>=-90&&lat<=90&&Double.isFinite(radius)&&radius>0&&radius<=policy.radius(type)&&capacity>0&&capacity<=policy.capacity(type),"provider profile exceeds regional scope or capacity");
        Object skills=p.get("serveIds");BusinessService.require(skills instanceof List&&!((List<?>)skills).isEmpty(),"at least one service skill required");
        db.update("INSERT INTO f_provider_profiles(provider_id,provider_type,city_code,serve_ids,lon,lat,radius_km,capacity,enabled) VALUES(?,?,?,?,?,?,?,?,1) ON DUPLICATE KEY UPDATE city_code=VALUES(city_code),serve_ids=VALUES(serve_ids),lon=VALUES(lon),lat=VALUES(lat),radius_km=VALUES(radius_km),capacity=VALUES(capacity),enabled=1",id,type,p.get("cityCode"),orders.encode(skills),lon,lat,radius,capacity);return Map.of("providerId",id);
    }
    Map<String,Object> profile(CourseIdentity.Identity actor){
        List<Map<String,Object>> settings=catalog.queryForList("SELECT city_code,lon,lat,can_pick_up,intention_scope FROM `jzo2o-customer`.serve_provider_settings WHERE id=? AND is_deleted=0",actor.id);
        if(!settings.isEmpty()){
            Map<String,Object> s=settings.get(0);BusinessService.require(BusinessService.number(s.get("can_pick_up"))==1,"provider has disabled pickup");
            List<Long> skills=catalog.queryForList("SELECT serve_item_id FROM `jzo2o-customer`.serve_skill WHERE serve_provider_id=? AND is_delete=0",Long.class,actor.id);
            if(!skills.isEmpty())saveProfile(actor.id,actor.type,Map.of("cityCode",s.get("city_code"),"serveIds",skills,"lon",s.get("lon"),"lat",s.get("lat")));
        }
        List<Map<String,Object>> rows=db.queryForList("SELECT * FROM f_provider_profiles WHERE provider_id=? AND provider_type=? AND enabled=1",actor.id,actor.type);BusinessService.require(!rows.isEmpty(),"configure provider service scope and skills first");return rows.get(0);
    }
    boolean eligible(Map<String,Object> order,Map<String,Object> profile){
        return eligible(order,profile,policies.forCity(order.get("city_code").toString()));
    }
    boolean eligible(Map<String,Object> order,Map<String,Object> profile,RegionPolicyService.Policy policy){
        Map<String,Object> detail=business.details(order.get("id").toString());if(detail.get("lon")==null||!Objects.equals(order.get("city_code"),profile.get("city_code")))return false;
        try{
            List<?> ids=json.readValue(profile.get("serve_ids").toString(),List.class);Set<String> allowed=new HashSet<>();for(Object id:ids)allowed.add(String.valueOf(id));
            String serve=order.get("serve_id").toString();Long item=catalog.queryForObject("SELECT serve_item_id FROM `jzo2o-foundations`.serve WHERE id=?",Long.class,serve);
            if(!allowed.contains(serve)&&!allowed.contains(String.valueOf(item)))return false;
        }catch(Exception e){return false;}
        double radius=Math.min(((Number)profile.get("radius_km")).doubleValue(),policy.radius(((Number)profile.get("provider_type")).intValue()));
        return distance(((Number)profile.get("lon")).doubleValue(),((Number)profile.get("lat")).doubleValue(),((Number)detail.get("lon")).doubleValue(),((Number)detail.get("lat")).doubleValue())<=radius;
    }
    public Object pool(CourseIdentity.Identity actor,boolean offersOnly){
        Map<String,Object> p=profile(actor);RegionPolicyService.Policy policy=policies.forCity(p.get("city_code").toString());List<Map<String,Object>> list=new ArrayList<>();
        if(activeCount(actor.id)>=capacity(p,policy))return Map.of("list",list,"total",0);
        for(Map<String,Object> row:db.queryForList("SELECT * FROM f_orders WHERE status='READY' ORDER BY appointment_at LIMIT 1000")){
            if(!eligible(row,p,policy))continue;String id=row.get("id").toString();
            if(!offersOnly&&policy.direct(BusinessService.instant(row.get("created_at")),BusinessService.instant(row.get("appointment_at"))))continue;
            if(offersOnly&&db.queryForObject("SELECT COUNT(*) FROM f_dispatch_offers WHERE order_id=? AND provider_id=? AND status='OFFERED'",Integer.class,id,actor.id)==0)continue;
            Map<String,Object> value=business.view(row),d=business.details(id);value.put("serveDistance",distance(((Number)p.get("lon")).doubleValue(),((Number)p.get("lat")).doubleValue(),((Number)d.get("lon")).doubleValue(),((Number)d.get("lat")).doubleValue()));list.add(value);
        }
        list.sort(Comparator.comparingDouble(x->((Number)x.get("serveDistance")).doubleValue()));return Map.of("list",list,"total",list.size());
    }
    public Object accept(String id,CourseIdentity.Identity actor){
        Map<String,Object> p=profile(actor),order=orders.order(id);RegionPolicyService.Policy policy=policies.forCity(order.get("city_code").toString());BusinessService.require(eligible(order,p,policy),"order outside provider city, skills or distance");
        tx.executeWithoutResult(t->{
            Map<String,Object> locked=db.queryForMap("SELECT * FROM f_provider_profiles WHERE provider_id=? FOR UPDATE",actor.id);
            db.queryForMap("SELECT status FROM f_orders WHERE id=? FOR UPDATE",id);
            if(policy.direct(BusinessService.instant(order.get("created_at")),BusinessService.instant(order.get("appointment_at"))))BusinessService.require(db.queryForObject("SELECT COUNT(*) FROM f_dispatch_offers WHERE order_id=? AND provider_id=? AND status='OFFERED'",Integer.class,id,actor.id)==1,"direct-dispatch order requires an active offer");
            BusinessService.require(activeCount(actor.id)<capacity(locked,policy),"provider at regional capacity");
            orders.transition(id,"accept",actor.id);db.update("UPDATE f_order_details SET provider_type=? WHERE order_id=?",actor.type,id);
            db.update("UPDATE f_dispatch_offers SET status=CASE WHEN provider_id=? THEN 'ACCEPTED' ELSE 'EXPIRED' END WHERE order_id=?",actor.id,id);
        });return business.view(id,actor);
    }
    public Object allocation(String id,long staff,CourseIdentity.Identity actor){
        business.own(id,actor);BusinessService.require(actor.type==3,"agency account required");
        BusinessService.require(db.queryForObject("SELECT COUNT(*) FROM f_agency_staff WHERE id=? AND institution_id=? AND enabled=1",Integer.class,staff,actor.id)==1||catalog.queryForObject("SELECT COUNT(*) FROM `jzo2o-customer`.institution_staff WHERE id=? AND institution_id=? AND is_deleted=0",Integer.class,staff,actor.id)==1,"staff not in current agency");
        BusinessService.require(db.update("UPDATE f_order_details SET staff_id=? WHERE order_id=? AND provider_type=3",staff,id)==1,"order is not assigned to agency");return business.view(id,actor);
    }
    public Object advance(String id,String action,CourseIdentity.Identity actor){
        Map<String,Object> row=business.own(id,actor),d=business.details(id);
        if(actor.type==3)BusinessService.require(d.get("staff_id")!=null,"allocate agency staff before service starts");
        long provider=BusinessService.number(row.get("provider_id"));orders.transition(id,action,provider);
        if(action.equals("complete"))db.update("UPDATE f_order_details SET completed_at=NOW(6) WHERE order_id=?",id);
        return business.view(id,actor);
    }
    public Object reject(String id,CourseIdentity.Identity actor){db.update("UPDATE f_dispatch_offers SET status='REJECTED' WHERE order_id=? AND provider_id=? AND status='OFFERED'",id,actor.id);return Map.of("rejected",true);}
    int activeCount(long provider){return db.queryForObject("SELECT COUNT(*) FROM f_orders WHERE provider_id=? AND status IN ('ASSIGNED','SERVING')",Integer.class,provider);}
    static int capacity(Map<String,Object> p,RegionPolicyService.Policy policy){return Math.min(((Number)p.get("capacity")).intValue(),policy.capacity(((Number)p.get("provider_type")).intValue()));}
    Instant entered(Map<String,Object> order){
        Map<String,Object> detail=business.details(order.get("id").toString());Object paid=detail.get("paid_at");
        if(paid!=null)return BusinessService.instant(paid);
        List<Timestamp> times=db.queryForList("SELECT created_at FROM f_fulfillment WHERE order_id=?",Timestamp.class,order.get("id"));
        return times.isEmpty()?BusinessService.instant(order.get("created_at")):times.get(0).toInstant();
    }
    @Scheduled(fixedDelay=5000,initialDelay=10000)
    public void offerNearby(){
        // Five seconds is the scan cadence; persisted regional deadlines control actual rounds.
        Instant now=db.queryForObject("SELECT NOW(6)",Timestamp.class).toInstant();
        for(Map<String,Object> order:db.queryForList("SELECT * FROM f_orders WHERE status='READY' ORDER BY appointment_at LIMIT 100")){
            try{
                RegionPolicyService.Policy policy=policies.forCity(order.get("city_code").toString());
                if(policy.dispatchable(BusinessService.instant(order.get("created_at")),BusinessService.instant(order.get("appointment_at")),entered(order),now))offerRound(order,policy);
            }catch(org.springframework.web.server.ResponseStatusException invalidPolicy){
                log.warn("order={} city={} regional dispatch skipped: {}",order.get("id"),order.get("city_code"),invalidPolicy.getReason());
            }
        }
    }
    void offerRound(Map<String,Object> order,RegionPolicyService.Policy policy){
        String id=order.get("id").toString();Map<String,Object> detail=business.details(id);if(detail.get("lon")==null)return;
        tx.executeWithoutResult(t->{
            Map<String,Object> current=db.queryForMap("SELECT status FROM f_orders WHERE id=? FOR UPDATE",id);if(!"READY".equals(current.get("status")))return;
            db.update("INSERT IGNORE INTO f_dispatch_rounds(order_id,next_round_at) VALUES(?,NOW(6))",id);
            Map<String,Object> round=db.queryForMap("SELECT * FROM f_dispatch_rounds WHERE order_id=? FOR UPDATE",id);
            Instant now=db.queryForObject("SELECT NOW(6)",Timestamp.class).toInstant();
            if(now.isBefore(BusinessService.instant(round.get("next_round_at"))))return;
            db.update("UPDATE f_dispatch_rounds SET next_round_at=?,round_no=round_no+1 WHERE order_id=?",Timestamp.from(now.plusSeconds(policy.roundSeconds)),id);
            List<Long> previous=db.queryForList("SELECT provider_id FROM f_dispatch_offers WHERE order_id=? AND status='OFFERED'",Long.class,id);
            db.update("UPDATE f_dispatch_offers SET status='EXPIRED' WHERE order_id=? AND status='OFFERED'",id);
            List<Map<String,Object>> candidates=new ArrayList<>();
            for(Map<String,Object> p:db.queryForList("SELECT * FROM f_provider_profiles WHERE enabled=1")){
                long provider=BusinessService.number(p.get("provider_id"));int active=activeCount(provider);
                if(!eligible(order,p,policy)||active>=capacity(p,policy))continue;
                if(db.queryForObject("SELECT COUNT(*) FROM f_dispatch_offers WHERE order_id=? AND provider_id=? AND status='REJECTED'",Integer.class,id,provider)>0)continue;
                List<Map<String,Object>> legacy=catalog.queryForList("SELECT status,score FROM `jzo2o-customer`.serve_provider WHERE id=?",provider);
                if(!legacy.isEmpty()&&BusinessService.number(legacy.get(0).get("status"))!=0)continue;
                List<Integer> pickup=catalog.queryForList("SELECT can_pick_up FROM `jzo2o-customer`.serve_provider_settings WHERE id=? AND is_deleted=0",Integer.class,provider);
                if(!pickup.isEmpty()&&pickup.get(0)!=1)continue;
                p.put("active_count",active);p.put("score",legacy.isEmpty()?0:legacy.get(0).getOrDefault("score",0));
                p.put("distance",distance(((Number)p.get("lon")).doubleValue(),((Number)p.get("lat")).doubleValue(),((Number)detail.get("lon")).doubleValue(),((Number)detail.get("lat")).doubleValue()));candidates.add(p);
            }
            sortCandidates(candidates,policy.strategy);
            Map<String,Object> chosen=candidates.stream().filter(p->!previous.contains(BusinessService.number(p.get("provider_id")))).findFirst().orElse(candidates.isEmpty()?null:candidates.get(0));
            if(chosen!=null)db.update("INSERT INTO f_dispatch_offers(order_id,provider_id,status,distance_km) VALUES(?,?,'OFFERED',?) ON DUPLICATE KEY UPDATE status='OFFERED',distance_km=VALUES(distance_km),created_at=NOW(6)",id,chosen.get("provider_id"),chosen.get("distance"));
        });
    }
    static void sortCandidates(List<Map<String,Object>> candidates,int strategy){
        Comparator<Map<String,Object>> priority=Comparator.comparingDouble(p->((Number)p.get("distance")).doubleValue());
        if(strategy==2)priority=Comparator.<Map<String,Object>>comparingDouble(p->p.get("score") instanceof Number?((Number)p.get("score")).doubleValue():0).reversed().thenComparing(priority);
        if(strategy==3)priority=Comparator.<Map<String,Object>>comparingInt(p->((Number)p.get("active_count")).intValue()).thenComparing(priority);
        candidates.sort(priority.thenComparingLong(p->BusinessService.number(p.get("provider_id"))));
    }
}
