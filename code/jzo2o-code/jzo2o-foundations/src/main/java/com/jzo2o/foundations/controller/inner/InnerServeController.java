package com.jzo2o.foundations.controller.inner;

import com.jzo2o.api.foundations.ServeApi;
import com.jzo2o.api.foundations.dto.response.ServeAggregationResDTO;
import com.jzo2o.foundations.service.IServeService;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/inner/serve")
public class InnerServeController implements ServeApi {
    private final IServeService serves;
    public InnerServeController(IServeService serves) { this.serves = serves; }
    @Override
    @GetMapping("/{id}")
    public ServeAggregationResDTO findById(@PathVariable("id") Long id) {
        return serves.findServeDetailById(id);
    }
}
