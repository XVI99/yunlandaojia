package com.jzo2o.customer.service;
import com.baomidou.mybatisplus.extension.service.IService;
import com.jzo2o.customer.model.domain.AgencyCertificationAudit;
import com.jzo2o.customer.model.dto.request.*;
import com.jzo2o.customer.model.dto.response.*;
import com.jzo2o.common.model.PageResult;
public interface IAgencyCertificationAuditService extends IService<AgencyCertificationAudit> {
    void applyCertification(AgencyCertificationAuditAddReqDTO request);
    RejectReasonResDTO queryCurrentUserLastRejectReason();
    PageResult<AgencyCertificationAuditResDTO> pageQuery(AgencyCertificationAuditPageQueryReqDTO query);
    void auditCertification(Long id, CertificationAuditReqDTO request);
}
