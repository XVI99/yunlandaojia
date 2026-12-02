package com.jzo2o.orders.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class BusinessServicePageTest {
    @Test void providerReleaseReturnsTheAuthorizedResultAfterOwnershipIsCleared(){
        Fixture f=new Fixture();f.add("released","READY");
        OrderCancelStrategyManager cancellation=mock(OrderCancelStrategyManager.class);
        org.springframework.test.util.ReflectionTestUtils.setField(f.service,"cancellation",cancellation);
        when(f.orders.order("released")).thenReturn(f.rows.get(0));
        doReturn(Map.of("id","released","ordersStatus",100)).when(f.service).view(anyMap());
        CourseIdentity.Identity provider=new CourseIdentity.Identity(9,2);
        assertNotNull(f.service.cancel("released",provider,"退单"));
        verify(cancellation).cancel("released",provider,"退单");
        verify(f.service,never()).view("released",provider);
    }
    static class Call {
        String sql;Object[] params;
        Call(String sql,Object[] params){this.sql=sql;this.params=params;}
    }
    static class Fixture {
        List<Map<String,Object>> rows=new ArrayList<>(),details=new ArrayList<>();
        Set<String> hidden=new HashSet<>();List<Call> calls=new ArrayList<>();
        OrderService orders=mock(OrderService.class);OrderArchive archive=mock(OrderArchive.class);
        JdbcTemplate db=mock(JdbcTemplate.class,invocation->{
            if(!invocation.getMethod().getName().equals("queryForList"))return RETURNS_DEFAULTS.answer(invocation);
            Object[] args=invocation.getArguments();String sql=(String)args[0];
            Object last=args[args.length-1];
            Object[] params=last instanceof Object[]?(Object[])last:Arrays.copyOfRange(args,args.length>1&&args[1] instanceof Class?2:1,args.length);
            calls.add(new Call(sql,params));
            if(sql.startsWith("SELECT * FROM f_orders"))return new ArrayList<>(rows);
            if(sql.startsWith("SELECT d.*,r.status AS refund_record_status")){
                Set<Object> ids=new HashSet<>(Arrays.asList(params));
                return details.stream().filter(d->ids.contains(d.get("order_id"))).collect(Collectors.toList());
            }
            if(sql.startsWith("SELECT order_id FROM f_order_visibility")){
                return Arrays.stream(params).filter(p->p instanceof String&&hidden.contains(p)).collect(Collectors.toList());
            }
            throw new AssertionError("Unexpected query: "+sql);
        });
        BusinessService service=spy(new BusinessService(db,mock(JdbcTemplate.class),orders,archive,
                mock(CouponService.class),mock(TransactionTemplate.class),new ObjectMapper(),mock(OrderPayments.class)));
        void add(String id,String status){
            Map<String,Object> row=new HashMap<>();row.put("id",id);row.put("user_id",9L);row.put("serve_id",1L);
            row.put("city_code","010");row.put("service_name","清洁");row.put("total_cents",10000L);row.put("status",status);
            for(String key:List.of("updated_at","created_at","appointment_at"))row.put(key,Timestamp.from(Instant.parse("2026-11-06T00:00:00Z")));
            rows.add(row);
        }
        @SuppressWarnings("unchecked")
        Map<String,Object> page(int type,Map<String,String> query,boolean historical){return (Map<String,Object>)service.page(new CourseIdentity.Identity(9L,type),query,historical);}
        @SuppressWarnings("unchecked")
        List<Map<String,Object>> list(Map<String,Object> page){return (List<Map<String,Object>>)page.get("list");}
    }
    @Test void batchesAssociatedReadsAndOnlyBuildsRequestedPage(){
        Fixture f=new Fixture();for(int i=299;i>=0;i--)f.add(String.format("o%03d",i),"READY");
        Map<String,Object> page=f.page(1,Map.of("pageNo","2","pageSize","10"),false);
        assertEquals(300,page.get("total"));assertEquals("o010",f.list(page).get(0).get("id"));
        assertEquals(7,f.calls.size()); // One candidate read plus 3 chunks of two associated reads.
        verify(f.service,times(10)).view(anyMap(),anyMap());
        verifyNoInteractions(f.orders);
        assertTrue(f.calls.get(0).sql.contains("user_id=?"));assertArrayEquals(new Object[]{9L},f.calls.get(0).params);
        for(Call call:f.calls)if(call.sql.contains("f_order_visibility")){
            assertEquals(9L,call.params[call.params.length-2]);assertEquals(1,call.params[call.params.length-1]);
            assertTrue(call.params.length<=130);
        }
    }
    @Test void refundAndVisibilityFiltersApplyBeforePagination(){
        Fixture f=new Fixture();for(String id:List.of("a","b","c","d"))f.add(id,"CANCELLED");
        f.details.add(Map.of("order_id","a","pay_status","REFUNDED"));
        f.details.add(Map.of("order_id","b","pay_status","REFUNDED","hidden",true));
        f.details.add(Map.of("order_id","c","pay_status","REFUNDED"));f.hidden.add("c");
        Map<String,Object> page=f.page(1,Map.of("ordersStatus","700","pageSize","1"),false);
        assertEquals(1,page.get("total"));Map<String,Object> first=f.list(page).get(0);
        assertEquals("a",first.get("id"));assertEquals(700,first.get("ordersStatus"));assertEquals(2,first.get("refundStatus"));
    }
    @Test void largePageNumberCannotOverflowIntoEarlierRecords(){
        Fixture f=new Fixture();f.add("a","READY");
        Map<String,Object> page=f.page(1,Map.of("pageNo",String.valueOf(Integer.MAX_VALUE),"pageSize","100"),false);
        assertTrue(f.list(page).isEmpty());assertEquals(1,page.get("total"));
        verify(f.service,never()).view(anyMap(),anyMap());
    }
    @Test void emptyCandidatesSkipAssociatedReads(){
        Fixture f=new Fixture();Map<String,Object> page=f.page(3,Map.of(),false);
        assertEquals(0,page.get("total"));assertEquals(1,f.calls.size());
        assertTrue(f.calls.get(0).sql.contains("provider_id=?"));
    }
    @Test void dateAndServiceStatusFiltersPreserveBoundaries(){
        Fixture f=new Fixture();f.add("a","ASSIGNED");f.add("b","SERVING");
        Map<String,Object> page=f.page(1,Map.of("serveStatus","2","minSortTime","2026-11-06 08:00:00","maxSortTime","2026-11-06 08:00:00"),false);
        assertEquals(1,page.get("total"));assertEquals("a",f.list(page).get(0).get("id"));
    }
    @Test void historyMergesBeforeStableSortAndBatchLoading(){
        Fixture f=new Fixture();f.add("b","COMPLETED");Map<String,Object> archived=new HashMap<>(f.rows.get(0));archived.put("id","a");
        when(f.archive.list(9L,4)).thenReturn(List.of(archived));
        Map<String,Object> page=f.page(4,Map.of(),true);
        assertEquals(2,page.get("total"));assertEquals("a",f.list(page).get(0).get("id"));
        assertTrue(f.calls.get(0).sql.contains("(1=1)"));assertEquals(3,f.calls.size());
    }
}
