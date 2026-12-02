package com.jzo2o.market.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.jzo2o.common.expcetions.BadRequestException;
import com.jzo2o.common.model.PageResult;
import com.jzo2o.common.utils.BeanUtils;
import com.jzo2o.market.mapper.CouponMapper;
import com.jzo2o.market.model.domain.Coupon;
import com.jzo2o.market.model.dto.request.CouponOperationPageQueryReqDTO;
import com.jzo2o.market.model.dto.response.CouponInfoResDTO;
import com.jzo2o.market.service.ICouponService;
import com.jzo2o.market.utils.MarketPaging;
import java.util.List;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CouponServiceImpl extends ServiceImpl<CouponMapper, Coupon> implements ICouponService {
    @javax.annotation.Resource private com.jzo2o.market.service.CouponLifecycleService lifecycle;
    @Override public List<CouponInfoResDTO> queryForList(Long last,Long user,Integer status){return lifecycle.mine(last,user,status);}
    @Override public List<com.jzo2o.api.market.dto.response.AvailableCouponsResDTO> getAvailable(java.math.BigDecimal total){return lifecycle.available(total);}
    @Override public com.jzo2o.api.market.dto.response.CouponUseResDTO use(com.jzo2o.api.market.dto.request.CouponUseReqDTO dto){return lifecycle.use(dto);}
    @Override public void useBack(com.jzo2o.api.market.dto.request.CouponUseBackReqDTO dto){lifecycle.useBack(dto);}
    @javax.annotation.Resource private com.jzo2o.market.service.CouponClaimService claims;
    @Override public java.util.Map<String,Object> seizeCoupon(com.jzo2o.market.model.dto.request.SeizeCouponReqDTO dto){
        return claims.claim(dto.getId(),com.jzo2o.mvc.utils.UserContext.currentUserId());
    }
    @Override
    public PageResult<CouponInfoResDTO> findByPage(CouponOperationPageQueryReqDTO dto) {
        if (dto.getActivityId() == null || dto.getActivityId() <= 0)
            throw new BadRequestException("请指定有效的活动编号");
        Page<Coupon> page = page(MarketPaging.page(dto, Coupon.class),
                new LambdaQueryWrapper<Coupon>().eq(Coupon::getActivityId, dto.getActivityId())
                    .eq(Coupon::getIsDeleted, 0));
        List<CouponInfoResDTO> rows = page.getRecords().stream().map(c -> {
            CouponInfoResDTO result = BeanUtils.copyBean(c, CouponInfoResDTO.class);
            if (c.getType() == 2 && c.getDiscountRate() != null) result.setDiscountRate(java.math.BigDecimal.valueOf(c.getDiscountRate(),1));
            return result;
        }).collect(Collectors.toList());
        return new PageResult<>(page.getPages(), page.getTotal(), rows);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void processExpireCoupon() { baseMapper.expireUnused(); }
}

