package com.jzo2o.customer.service;
import com.baomidou.mybatisplus.extension.service.IService;
import com.jzo2o.customer.model.domain.WorkerCertificationAudit;
import com.jzo2o.customer.model.dto.request.*;
import com.jzo2o.customer.model.dto.response.*;
import com.jzo2o.common.model.PageResult;
public interface IWorkerCertificationAuditService extends IService<WorkerCertificationAudit> {
    void applyCertification(WorkerCertificationAuditAddReqDTO request);
    RejectReasonResDTO queryCurrentUserLastRejectReason();
    PageResult<WorkerCertificationAuditResDTO> pageQuery(WorkerCertificationAuditPageQueryReqDTO query);
    void auditCertification(Long id, CertificationAuditReqDTO request);
}
