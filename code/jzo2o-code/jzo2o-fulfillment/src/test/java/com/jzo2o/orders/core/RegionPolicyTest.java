package com.jzo2o.orders.core;

import java.time.Instant;
import java.util.HashMap;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RegionPolicyTest {
    static Map<String,Object> defaults() {
        return new HashMap<>(Map.of("staff_receive_order_max",10,"institution_receive_order_max",100,
                "staff_serve_radius",50,"institution_serve_radius",200,"diversion_interval",120,
                "seize_timeout_interval",60,"dispatch_per_round_interval",180,"dispatch_strategy",1));
    }
    @Test void capacityAndRadiusDistinguishWorkerAndAgency() {
        RegionPolicyService.Policy p=new RegionPolicyService.Policy(defaults());
        assertEquals(10,p.capacity(2));assertEquals(100,p.capacity(3));
        assertEquals(50,p.radius(2));assertEquals(200,p.radius(3));
        assertEquals(180,p.roundSeconds);
    }
    @Test void diversionUsesBookingLeadTimeRatherThanTimeRemainingNow() {
        RegionPolicyService.Policy p=new RegionPolicyService.Policy(defaults());Instant created=Instant.parse("2026-10-29T00:00:00Z");
        assertTrue(p.direct(created,created.plusSeconds(7200)));
        assertFalse(p.direct(created,created.plusSeconds(7201)));
    }
    @Test void seizureTimeoutBeginsWhenPaidOrderEntersSeizure() {
        RegionPolicyService.Policy p=new RegionPolicyService.Policy(defaults());Instant created=Instant.parse("2026-10-29T00:00:00Z"),paid=created.plusSeconds(1800),appointment=created.plusSeconds(14400);
        assertFalse(p.dispatchable(created,appointment,paid,paid.plusSeconds(3599)));
        assertTrue(p.dispatchable(created,appointment,paid,paid.plusSeconds(3600)));
        assertTrue(p.dispatchable(created,created.plusSeconds(3600),paid,paid));
    }
    @Test void currentCityConfigurationIsReadOnEveryOperation() {
        JdbcTemplate db=mock(JdbcTemplate.class);Map<String,Object> first=defaults(),second=defaults();second.put("staff_receive_order_max",2);
        when(db.queryForList("SELECT * FROM `jzo2o-foundations`.config_region WHERE city_code=?","010"))
                .thenReturn(List.of(first),List.of(second));
        RegionPolicyService service=new RegionPolicyService(db);
        assertEquals(10,service.forCity("010").capacity(2));assertEquals(2,service.forCity("010").capacity(2));
    }
    @Test void missingOrInvalidConfigurationFailsClosed() {
        JdbcTemplate db=mock(JdbcTemplate.class);
        when(db.queryForList("SELECT * FROM `jzo2o-foundations`.config_region WHERE city_code=?","000")).thenReturn(List.of());
        assertThrows(ResponseStatusException.class,()->new RegionPolicyService(db).forCity("000"));
        Map<String,Object> missing=defaults();missing.remove("staff_serve_radius");assertThrows(ResponseStatusException.class,()->new RegionPolicyService.Policy(missing));
        Map<String,Object> zero=defaults();zero.put("dispatch_per_round_interval",0);assertThrows(ResponseStatusException.class,()->new RegionPolicyService.Policy(zero));
    }
    @Test void lowerRegionalLimitOverridesPreviouslySavedProviderCapacity() {
        Map<String,Object> row=defaults();row.put("staff_receive_order_max",2);
        assertEquals(2,DispatchService.capacity(Map.of("provider_type",2,"capacity",10),new RegionPolicyService.Policy(row)));
        assertEquals(1,DispatchService.capacity(Map.of("provider_type",2,"capacity",1),new RegionPolicyService.Policy(row)));
    }
    @Test void dispatchStrategiesChooseDistanceScoreOrCurrentWorkload() {
        Map<String,Object> near=Map.of("provider_id",1L,"distance",1.0,"score",3.0,"active_count",2);
        Map<String,Object> bestScore=Map.of("provider_id",2L,"distance",3.0,"score",5.0,"active_count",1);
        Map<String,Object> leastBusy=Map.of("provider_id",3L,"distance",5.0,"score",4.0,"active_count",0);
        for(int strategy=1;strategy<=3;strategy++){
            List<Map<String,Object>> candidates=new ArrayList<>(List.of(leastBusy,bestScore,near));
            DispatchService.sortCandidates(candidates,strategy);
            assertEquals((long)strategy,candidates.get(0).get("provider_id"));
        }
    }
}
