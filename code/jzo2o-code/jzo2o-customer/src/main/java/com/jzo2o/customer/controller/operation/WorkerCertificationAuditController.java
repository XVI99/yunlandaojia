package com.jzo2o.customer.controller.operation;
import com.jzo2o.customer.service.IWorkerCertificationAuditService;
import com.jzo2o.customer.model.dto.request.*;
import com.jzo2o.customer.model.dto.response.WorkerCertificationAuditResDTO;
import com.jzo2o.common.model.PageResult;
import org.springframework.web.bind.annotation.*;
import javax.annotation.Resource;
@RestController("operationWorkerCertificationAuditController")
@RequestMapping("/operation/worker-certification-audit")
public class WorkerCertificationAuditController {
    @Resource private IWorkerCertificationAuditService service;
    @GetMapping("/page") public PageResult<WorkerCertificationAuditResDTO> page(WorkerCertificationAuditPageQueryReqDTO query) {return service.pageQuery(query);}
    @PutMapping("/audit/{id}") public void audit(@PathVariable Long id,CertificationAuditReqDTO request) {service.auditCertification(id,request);}
}
