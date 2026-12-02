package com.jzo2o.market.service;

import com.jzo2o.common.model.PageResult;
import com.jzo2o.market.model.domain.Activity;
import com.baomidou.mybatisplus.extension.service.IService;
import com.jzo2o.market.model.dto.request.ActivityQueryForPageReqDTO;
import com.jzo2o.market.model.dto.request.ActivitySaveReqDTO;
import com.jzo2o.market.model.dto.response.ActivityInfoResDTO;
import com.jzo2o.market.model.dto.response.SeizeCouponInfoResDTO;

import java.util.List;

/**
 * <p>
 *  服务类
 * </p>
 *
 * @author itcast
 * @since 2023-09-16
 */
public interface IActivityService extends IService<Activity> {

    /**
     * 新增或修改一个优惠券活动
     *
     * @param dto 优惠券活动
     */
    void saveOrUpdateActivity(ActivitySaveReqDTO dto);
    PageResult<ActivityInfoResDTO> findByPage(ActivityQueryForPageReqDTO dto);
    ActivityInfoResDTO findById(Long id);
    void revoke(Long id);
    void updateStatus();
    void preHeat();
    List<SeizeCouponInfoResDTO> queryForListFromCache(Integer tabType);
}
