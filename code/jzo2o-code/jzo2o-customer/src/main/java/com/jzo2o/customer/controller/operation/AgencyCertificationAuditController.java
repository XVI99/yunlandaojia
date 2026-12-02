package com.jzo2o.customer.controller.operation;
import com.jzo2o.customer.service.IAgencyCertificationAuditService;
import com.jzo2o.customer.model.dto.request.*;
import com.jzo2o.customer.model.dto.response.AgencyCertificationAuditResDTO;
import com.jzo2o.common.model.PageResult;
import org.springframework.web.bind.annotation.*;
import javax.annotation.Resource;
@RestController("operationAgencyCertificationAuditController")
@RequestMapping("/operation/agency-certification-audit")
public class AgencyCertificationAuditController {
    @Resource private IAgencyCertificationAuditService service;
    @GetMapping("/page") public PageResult<AgencyCertificationAuditResDTO> page(AgencyCertificationAuditPageQueryReqDTO query) {return service.pageQuery(query);}
    @PutMapping("/audit/{id}") public void audit(@PathVariable Long id,CertificationAuditReqDTO request) {service.auditCertification(id,request);}
}
