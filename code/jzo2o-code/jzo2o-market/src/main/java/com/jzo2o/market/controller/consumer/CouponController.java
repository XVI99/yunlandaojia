package com.jzo2o.market.controller.consumer;
import com.jzo2o.market.service.ICouponService;
import com.jzo2o.market.model.dto.request.SeizeCouponReqDTO;
import java.util.Map;
import javax.validation.Valid;
import org.springframework.web.bind.annotation.*;
@RestController("consumerCouponController")
@RequestMapping("/consumer/coupon")
public class CouponController {
    private final ICouponService coupons;
    public CouponController(ICouponService coupons){this.coupons=coupons;}
    @PostMapping("/seize") public Map<String,Object> seize(@Valid @RequestBody SeizeCouponReqDTO body){return coupons.seizeCoupon(body);}
    @GetMapping("/my")
    public java.util.List<com.jzo2o.market.model.dto.response.CouponInfoResDTO> mine(
            @RequestParam(required=false) Long lastId,@RequestParam(defaultValue="1") Integer status){
        return coupons.queryForList(lastId,com.jzo2o.mvc.utils.UserContext.currentUserId(),status);
    }
}
