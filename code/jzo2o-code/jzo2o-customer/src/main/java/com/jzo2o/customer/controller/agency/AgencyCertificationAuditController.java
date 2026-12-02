package com.jzo2o.customer.controller.agency;
import com.jzo2o.customer.service.IAgencyCertificationAuditService;
import com.jzo2o.customer.model.dto.request.AgencyCertificationAuditAddReqDTO;
import org.springframework.web.bind.annotation.*;
import javax.validation.Valid;
import javax.annotation.Resource;
@RestController("agencyCertificationAuditController")
@RequestMapping("/agency/agency-certification-audit")
public class AgencyCertificationAuditController {
    @Resource private IAgencyCertificationAuditService service;
    @PostMapping public void submit(@RequestBody @Valid AgencyCertificationAuditAddReqDTO request) {service.applyCertification(request);}
    @GetMapping("/rejectReason") public com.jzo2o.customer.model.dto.response.RejectReasonResDTO rejectReason() {return service.queryCurrentUserLastRejectReason();}
}
