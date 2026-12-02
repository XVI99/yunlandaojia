package com.jzo2o.customer.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.jzo2o.customer.mapper.WorkerCertificationAuditMapper;
import com.jzo2o.customer.mapper.WorkerCertificationMapper;
import com.jzo2o.customer.model.domain.*;
import com.jzo2o.customer.model.dto.request.*;
import com.jzo2o.customer.model.dto.response.WorkerCertificationAuditResDTO;
import com.jzo2o.common.model.PageResult;
import com.jzo2o.common.expcetions.BadRequestException;
import com.jzo2o.mvc.utils.UserContext;
import com.jzo2o.mysql.utils.PageHelperUtils;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.jdbc.core.JdbcTemplate;
import javax.annotation.Resource;
import java.time.LocalDateTime;
import java.util.Objects;

@Service
public class WorkerCertificationAuditServiceImpl extends ServiceImpl<WorkerCertificationAuditMapper,WorkerCertificationAudit> implements com.jzo2o.customer.service.IWorkerCertificationAuditService {
    @Resource private WorkerCertificationMapper certificationMapper;
    @Resource private JdbcTemplate jdbc;
    @Resource private ImageReferenceService images;

    // Lock the provider row so duplicate submissions cannot create two pending applications.
    private void lockProvider(Long id) {
        if(jdbc.queryForList("SELECT id FROM serve_provider WHERE id=? AND type=? FOR UPDATE",id,2).isEmpty())
            throw new BadRequestException("服务人员或机构不存在");
    }

    @Transactional(rollbackFor=Exception.class)
    public void applyCertification(WorkerCertificationAuditAddReqDTO request) {
        if (!Integer.valueOf(2).equals(UserContext.currentUser().getUserType())) throw new BadRequestException("身份不匹配");
        Long id=UserContext.currentUserId(); lockProvider(id);
        WorkerCertification current=certificationMapper.selectById(id);
        if(current!=null && (Objects.equals(current.getCertificationStatus(),1) || Objects.equals(current.getCertificationStatus(),2)))
            throw new BadRequestException("认证正在审核或已通过，请勿重复提交");
        request.setFrontImg(images.reference(request.getFrontImg()));
        request.setBackImg(images.reference(request.getBackImg()));
        request.setCertificationMaterial(images.reference(request.getCertificationMaterial()));
        WorkerCertificationAudit audit=BeanUtil.toBean(request,WorkerCertificationAudit.class);
        audit.setId(null); audit.setServeProviderId(id); audit.setAuditStatus(0); audit.setCertificationStatus(1);
        save(audit);
        boolean fresh=current==null;
        if(fresh) current=new WorkerCertification();
        current.setId(id); current.setCertificationStatus(1);
        current.setName(request.getName());
        current.setIdCardNo(request.getIdCardNo());
        current.setFrontImg(request.getFrontImg());
        current.setBackImg(request.getBackImg());
        current.setCertificationMaterial(request.getCertificationMaterial());
        if(fresh) certificationMapper.insert(current); else certificationMapper.updateById(current);
    }

    public com.jzo2o.customer.model.dto.response.RejectReasonResDTO queryCurrentUserLastRejectReason() {
        WorkerCertificationAudit latest=lambdaQuery().eq(WorkerCertificationAudit::getServeProviderId,UserContext.currentUserId())
            .orderByDesc(WorkerCertificationAudit::getId).last("LIMIT 1").one();
        return new com.jzo2o.customer.model.dto.response.RejectReasonResDTO(latest!=null && Objects.equals(latest.getCertificationStatus(),3)?latest.getRejectReason():null);
    }

    public PageResult<WorkerCertificationAuditResDTO> pageQuery(WorkerCertificationAuditPageQueryReqDTO query) {
        if(!Integer.valueOf(4).equals(UserContext.currentUser().getUserType())) throw new BadRequestException("需要运营权限");
        if(query.getPageNo()==null || query.getPageNo()<1 || query.getPageSize()==null || query.getPageSize()<1 || query.getPageSize()>100)
            throw new BadRequestException("分页参数不合法");
        LambdaQueryWrapper<WorkerCertificationAudit> w=new LambdaQueryWrapper<>();
        w.like(query.getName()!=null && !query.getName().isBlank(),WorkerCertificationAudit::getName,query.getName())
         .eq(query.getIdCardNo()!=null && !query.getIdCardNo().isBlank(),WorkerCertificationAudit::getIdCardNo,query.getIdCardNo())
         .eq(query.getAuditStatus()!=null,WorkerCertificationAudit::getAuditStatus,query.getAuditStatus())
         .eq(query.getCertificationStatus()!=null,WorkerCertificationAudit::getCertificationStatus,query.getCertificationStatus())
         .orderByDesc(WorkerCertificationAudit::getId);
        return PageResult.of(PageHelperUtils.selectPage(query,()->baseMapper.selectList(w)),WorkerCertificationAuditResDTO.class);
    }

    @Transactional(rollbackFor=Exception.class)
    public void auditCertification(Long id,CertificationAuditReqDTO request) {
        if(!Integer.valueOf(4).equals(UserContext.currentUser().getUserType())) throw new BadRequestException("需要运营权限");
        if(!Objects.equals(request.getCertificationStatus(),2) && !Objects.equals(request.getCertificationStatus(),3))
            throw new BadRequestException("请选择通过或驳回");
        if(Objects.equals(request.getCertificationStatus(),3) && (request.getRejectReason()==null || request.getRejectReason().isBlank()))
            throw new BadRequestException("请填写驳回原因");
        WorkerCertificationAudit application=getById(id);
        if(application==null) throw new BadRequestException("认证申请不存在");
        lockProvider(application.getServeProviderId());
        application=lambdaQuery().eq(WorkerCertificationAudit::getId,id).last("FOR UPDATE").one();
        if(!Objects.equals(application.getAuditStatus(),0)) throw new BadRequestException("申请已审核，请勿重复操作");
        WorkerCertificationAudit latest=lambdaQuery().eq(WorkerCertificationAudit::getServeProviderId,application.getServeProviderId())
                .orderByDesc(WorkerCertificationAudit::getId).last("LIMIT 1").one();
        if(!id.equals(latest.getId())) throw new BadRequestException("仅可审核最新申请");
        application.setAuditStatus(1); application.setCertificationStatus(request.getCertificationStatus());
        application.setRejectReason(Objects.equals(request.getCertificationStatus(),3)?request.getRejectReason():"");
        application.setAuditorId(UserContext.currentUserId()); application.setAuditorName(UserContext.currentUser().getName());
        application.setAuditTime(LocalDateTime.now()); updateById(application);
        WorkerCertification current=certificationMapper.selectById(application.getServeProviderId());
        current.setCertificationStatus(request.getCertificationStatus());
        if(Objects.equals(request.getCertificationStatus(),2)) current.setCertificationTime(LocalDateTime.now());
        certificationMapper.updateById(current);
        if(Objects.equals(request.getCertificationStatus(),2)) {
            jdbc.update("UPDATE serve_provider SET name=? WHERE id=?",application.getName(),application.getServeProviderId());
        }
    }
}
