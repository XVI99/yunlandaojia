package com.jzo2o.market.controller.operation;

import com.jzo2o.common.model.PageResult;
import com.jzo2o.market.model.dto.request.ActivityQueryForPageReqDTO;
import com.jzo2o.market.model.dto.request.ActivitySaveReqDTO;
import com.jzo2o.market.model.dto.response.ActivityInfoResDTO;
import com.jzo2o.market.service.IActivityService;
import io.swagger.annotations.Api;
import io.swagger.annotations.ApiOperation;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.validation.Valid;

@RestController("operationActivityController")
@RequestMapping("/operation/activity")
@Api(tags = "运营端 - 优惠券活动相关接口")
public class ActivityController {

    private static final Logger log = LoggerFactory.getLogger(ActivityController.class);

    @Autowired
    private IActivityService activityService;

    @ApiOperation("新增或修改一个优惠券活动")
    @PostMapping("/save")
    public void saveOrUpdate(@Valid @RequestBody ActivitySaveReqDTO dto) {
        activityService.saveOrUpdateActivity(dto);
        // 后续联调补充：保存成功后立即预热活动缓存。
        refreshActivityCache();
    }

    @ApiOperation("运营端分页查询活动")
    @GetMapping("/page")
    public PageResult<ActivityInfoResDTO> findByPage(ActivityQueryForPageReqDTO dto) {
        return activityService.findByPage(dto);
    }

    @ApiOperation("查询活动详情")
    @GetMapping("/{id}")
    public ActivityInfoResDTO getDetail(@PathVariable("id") Long id) {
        return activityService.findById(id);
    }

    @ApiOperation("活动撤销")
    @PostMapping("/revoke/{id}")
    public void revoke(@PathVariable("id") Long id) {
        activityService.revoke(id);
        // 后续联调补充：撤销成功后刷新活动列表缓存。
        refreshActivityCache();
    }

    private void refreshActivityCache() {
        try {
            activityService.preHeat();
        } catch (RuntimeException e) {
            log.warn("活动变更已提交，缓存刷新等待定时重试", e);
        }
    }
}

