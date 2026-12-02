package com.jzo2o.customer.controller.worker;
import com.jzo2o.customer.service.IWorkerCertificationAuditService;
import com.jzo2o.customer.model.dto.request.WorkerCertificationAuditAddReqDTO;
import org.springframework.web.bind.annotation.*;
import javax.validation.Valid;
import javax.annotation.Resource;
@RestController("workerCertificationAuditController")
@RequestMapping("/worker/worker-certification-audit")
public class WorkerCertificationAuditController {
    @Resource private IWorkerCertificationAuditService service;
    @PostMapping public void submit(@RequestBody @Valid WorkerCertificationAuditAddReqDTO request) {service.applyCertification(request);}
    @GetMapping("/rejectReason") public com.jzo2o.customer.model.dto.response.RejectReasonResDTO rejectReason() {return service.queryCurrentUserLastRejectReason();}
}
