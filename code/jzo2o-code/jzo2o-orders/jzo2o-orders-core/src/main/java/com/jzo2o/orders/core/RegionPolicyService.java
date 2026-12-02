package com.jzo2o.orders.core;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Read authoritative city policy on each operation; do not silently use laboratory defaults. */
@Service
public class RegionPolicyService {
    private final JdbcTemplate catalog;
    RegionPolicyService(@Qualifier("catalogJdbc") JdbcTemplate catalog) { this.catalog = catalog; }

    public Policy forCity(String city) {
        List<Map<String,Object>> rows = catalog.queryForList(
                "SELECT * FROM `jzo2o-foundations`.config_region WHERE city_code=?", city);
        BusinessService.require(rows.size() == 1, "configure exactly one regional policy for the city");
        return new Policy(rows.get(0));
    }

    public static class Policy {
        final int staffMax, agencyMax, staffRadius, agencyRadius, diversionMinutes, seizeMinutes, roundSeconds, strategy;
        Policy(Map<String,Object> row) {
            staffMax = number(row,"staff_receive_order_max",1);
            agencyMax = number(row,"institution_receive_order_max",1);
            staffRadius = number(row,"staff_serve_radius",1);
            agencyRadius = number(row,"institution_serve_radius",1);
            diversionMinutes = number(row,"diversion_interval",0);
            seizeMinutes = number(row,"seize_timeout_interval",0);
            roundSeconds = number(row,"dispatch_per_round_interval",1);
            strategy = number(row,"dispatch_strategy",1);
            BusinessService.require(strategy <= 3, "unsupported regional dispatch strategy");
        }
        private static int number(Map<String,Object> row,String key,int min) {
            Object value=row.get(key);
            BusinessService.require(value instanceof Number, "missing regional policy field: "+key);
            int result=((Number)value).intValue();
            BusinessService.require(result>=min, "invalid regional policy field: "+key);
            return result;
        }
        int capacity(int type) { return type==3 ? agencyMax : staffMax; }
        int radius(int type) { return type==3 ? agencyRadius : staffRadius; }
        boolean direct(Instant created,Instant appointment) {
            return Duration.between(created,appointment).compareTo(Duration.ofMinutes(diversionMinutes))<=0;
        }
        boolean dispatchable(Instant created,Instant appointment,Instant entered,Instant now) {
            return direct(created,appointment) || !now.isBefore(entered.plus(Duration.ofMinutes(seizeMinutes)));
        }
    }
}
