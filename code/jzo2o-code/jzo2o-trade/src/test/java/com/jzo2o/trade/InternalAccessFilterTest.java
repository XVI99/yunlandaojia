package com.jzo2o.trade;

import com.jzo2o.trade.config.InternalAccessFilter;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import static org.junit.jupiter.api.Assertions.*;

class InternalAccessFilterTest {
    private MockHttpServletRequest request(String path,String key) {
        MockHttpServletRequest request=new MockHttpServletRequest("POST","/trade"+path);
        request.setContextPath("/trade");if(key!=null)request.addHeader("X-Trade-Key",key);return request;
    }
    @Test void unauthenticatedCallCannotCreatePayment() throws Exception {
        MockHttpServletResponse response=new MockHttpServletResponse();
        new InternalAccessFilter("server-key",true,false).doFilter(request("/inner/native",null),response,
                (q,r)->fail("unauthenticated call reached controller"));
        assertEquals(403,response.getStatus());
    }
    @Test void disabledMerchantCannotCreateRealPayment() throws Exception {
        MockHttpServletResponse response=new MockHttpServletResponse();
        new InternalAccessFilter("server-key",false,false).doFilter(request("/inner/native","server-key"),response,
                (q,r)->fail("disabled payment reached controller"));
        assertEquals(503,response.getStatus());
    }
    @Test void localBusinessKeyLookupStillWorksWithoutContactingMerchant() throws Exception {
        MockHttpServletResponse response=new MockHttpServletResponse();boolean[] passed={false};
        new InternalAccessFilter("server-key",false,false).doFilter(request("/inner/tradings/findByProductOrder","server-key"),
                response,(q,r)->passed[0]=true);
        assertTrue(passed[0]);
    }
    @Test void queryOnlySandboxDoesNotAcceptPublicNotifications() throws Exception {
        MockHttpServletResponse response=new MockHttpServletResponse();
        new InternalAccessFilter("server-key",true,false).doFilter(request("/open/notify/ALI_PAY",null),response,
                (q,r)->fail("disabled callback reached controller"));
        assertEquals(503,response.getStatus());
    }
}
