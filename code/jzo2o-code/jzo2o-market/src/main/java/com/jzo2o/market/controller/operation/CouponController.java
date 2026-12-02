package com.jzo2o.market.controller.operation;

import com.jzo2o.common.model.PageResult;
import com.jzo2o.market.model.dto.request.CouponOperationPageQueryReqDTO;
import com.jzo2o.market.model.dto.response.CouponInfoResDTO;
import com.jzo2o.market.service.ICouponService;
import io.swagger.annotations.*;
import javax.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/operation/coupon")
@Api(tags="运营端 - 优惠券记录")
public class CouponController {
    private final ICouponService coupons;
    public CouponController(ICouponService coupons) { this.coupons=coupons; }
    @GetMapping("/page") @ApiOperation("按活动分页查询领取记录")
    public PageResult<CouponInfoResDTO> findByPage(@Valid CouponOperationPageQueryReqDTO dto) { return coupons.findByPage(dto); }
}

