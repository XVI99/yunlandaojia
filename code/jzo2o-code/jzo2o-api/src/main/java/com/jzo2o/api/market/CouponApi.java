package com.jzo2o.api.market;

import com.jzo2o.api.market.dto.request.CouponUseBackReqDTO;
import com.jzo2o.api.market.dto.request.CouponUseReqDTO;
import com.jzo2o.api.market.dto.response.AvailableCouponsResDTO;
import com.jzo2o.api.market.dto.response.CouponUseResDTO;
import com.jzo2o.common.model.Result;
import java.math.BigDecimal;
import java.util.List;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.*;

/** Service credentials and the delegated user are explicit; browser tokens cannot invoke writes. */
@FeignClient(contextId="courseCouponApi", name="jzo2o-market",
        url="${app.market-url:http://127.0.0.1:11510}", path="/market/inner/coupon")
public interface CouponApi {
    @GetMapping("/getAvailable")
    Result<List<AvailableCouponsResDTO>> getAvailable(@RequestHeader("X-Market-Key") String key,
            @RequestHeader("X-Market-User") long user, @RequestParam("totalAmount") BigDecimal total);

    @PostMapping("/use")
    Result<CouponUseResDTO> use(@RequestHeader("X-Market-Key") String key,
            @RequestHeader("X-Market-User") long user,
            @RequestHeader(value="TX_XID",required=false) String xid, @RequestBody CouponUseReqDTO body);

    @PostMapping("/useBack")
    Result<Void> useBack(@RequestHeader("X-Market-Key") String key,
            @RequestHeader("X-Market-User") long user,
            @RequestHeader(value="TX_XID",required=false) String xid, @RequestBody CouponUseBackReqDTO body);
}
