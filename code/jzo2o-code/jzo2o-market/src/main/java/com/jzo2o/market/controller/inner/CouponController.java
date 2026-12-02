package com.jzo2o.market.controller.inner;

import com.jzo2o.api.market.dto.request.*;
import com.jzo2o.api.market.dto.response.*;
import com.jzo2o.market.service.ICouponService;
import com.jzo2o.common.model.Result;
import java.math.BigDecimal;
import java.util.List;
import org.springframework.web.bind.annotation.*;

@RestController("innerCouponController")
@RequestMapping("/inner/coupon")
public class CouponController {
    private final ICouponService coupons;
    public CouponController(ICouponService coupons){this.coupons=coupons;}
    @GetMapping("/getAvailable") public Result<List<AvailableCouponsResDTO>> available(@RequestParam BigDecimal totalAmount){return Result.ok(coupons.getAvailable(totalAmount));}
    @PostMapping("/use") public Result<CouponUseResDTO> use(@RequestBody CouponUseReqDTO body){return Result.ok(coupons.use(body));}
    @PostMapping("/useBack") public Result<Void> useBack(@RequestBody CouponUseBackReqDTO body){coupons.useBack(body);return Result.ok();}
}
