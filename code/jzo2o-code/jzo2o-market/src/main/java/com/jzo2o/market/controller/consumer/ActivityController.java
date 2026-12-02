package com.jzo2o.market.controller.consumer;
import com.jzo2o.market.service.IActivityService;
import com.jzo2o.market.model.dto.response.SeizeCouponInfoResDTO;
import java.util.List;
import org.springframework.web.bind.annotation.*;
@RestController("consumerActivityController")
@RequestMapping("/consumer/activity")
public class ActivityController {
    private final IActivityService activities;
    public ActivityController(IActivityService activities){this.activities=activities;}
    @GetMapping("/list") public List<SeizeCouponInfoResDTO> list(@RequestParam(defaultValue="1")Integer tabType){return activities.queryForListFromCache(tabType);}
}
