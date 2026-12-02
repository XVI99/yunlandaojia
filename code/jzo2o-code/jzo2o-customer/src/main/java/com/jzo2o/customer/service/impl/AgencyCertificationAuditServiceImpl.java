package com.jzo2o.customer.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.jzo2o.customer.mapper.AgencyCertificationAuditMapper;
import com.jzo2o.customer.mapper.AgencyCertificationMapper;
import com.jzo2o.customer.model.domain.*;
import com.jzo2o.customer.model.dto.request.*;
import com.jzo2o.customer.model.dto.response.AgencyCertificationAuditResDTO;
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
public class AgencyCertificationAuditServiceImpl extends ServiceImpl<AgencyCertificationAuditMapper,AgencyCertificationAudit> implements com.jzo2o.customer.service.IAgencyCertificationAuditService {
    @Resource private AgencyCertificationMapper certificationMapper;
    @Resource private JdbcTemplate jdbc;
    @Resource private ImageReferenceService images;

    // Lock the provider row so duplicate submissions cannot create two pending applications.
    private void lockProvider(Long id) {
        if(jdbc.queryForList("SELECT id FROM serve_provider WHERE id=? AND type=? FOR UPDATE",id,3).isEmpty())
            throw new BadRequestException("服务人员或机构不存在");
    }

    @Transactional(rollbackFor=Exception.class)
    public void applyCertification(AgencyCertificationAuditAddReqDTO request) {
        if (!Integer.valueOf(3).equals(UserContext.currentUser().getUserType())) throw new BadRequestException("身份不匹配");
        Long id=UserContext.currentUserId(); lockProvider(id);
        AgencyCertification current=certificationMapper.selectById(id);
        if(current!=null && (Objects.equals(current.getCertificationStatus(),1) || Objects.equals(current.getCertificationStatus(),2)))
            throw new BadRequestException("认证正在审核或已通过，请勿重复提交");
        request.setBusinessLicense(images.reference(request.getBusinessLicense()));
        AgencyCertificationAudit audit=BeanUtil.toBean(request,AgencyCertificationAudit.class);
        audit.setId(null); audit.setServeProviderId(id); audit.setAuditStatus(0); audit.setCertificationStatus(1);
        save(audit);
        boolean fresh=current==null;
        if(fresh) current=new AgencyCertification();
        current.setId(id); current.setCertificationStatus(1);
        current.setName(request.getName());
        current.setIdNumber(request.getIdNumber());
        current.setLegalPersonName(request.getLegalPersonName());
        current.setLegalPersonIdCardNo(request.getLegalPersonIdCardNo());
        current.setBusinessLicense(request.getBusinessLicense());
        if(fresh) certificationMapper.insert(current); else certificationMapper.updateById(current);
    }

    public com.jzo2o.customer.model.dto.response.RejectReasonResDTO queryCurrentUserLastRejectReason() {
        AgencyCertificationAudit latest=lambdaQuery().eq(AgencyCertificationAudit::getServeProviderId,UserContext.currentUserId())
            .orderByDesc(AgencyCertificationAudit::getId).last("LIMIT 1").one();
        return new com.jzo2o.customer.model.dto.response.RejectReasonResDTO(latest!=null && Objects.equals(latest.getCertificationStatus(),3)?latest.getRejectReason():null);
    }

    public PageResult<AgencyCertificationAuditResDTO> pageQuery(AgencyCertificationAuditPageQueryReqDTO query) {
        if(!Integer.valueOf(4).equals(UserContext.currentUser().getUserType())) throw new BadRequestException("需要运营权限");
        if(query.getPageNo()==null || query.getPageNo()<1 || query.getPageSize()==null || query.getPageSize()<1 || query.getPageSize()>100)
            throw new BadRequestException("分页参数不合法");
        LambdaQueryWrapper<AgencyCertificationAudit> w=new LambdaQueryWrapper<>();
        w.like(query.getName()!=null && !query.getName().isBlank(),AgencyCertificationAudit::getName,query.getName())
         .like(query.getLegalPersonName()!=null && !query.getLegalPersonName().isBlank(),AgencyCertificationAudit::getLegalPersonName,query.getLegalPersonName())
         .eq(query.getAuditStatus()!=null,AgencyCertificationAudit::getAuditStatus,query.getAuditStatus())
         .eq(query.getCertificationStatus()!=null,AgencyCertificationAudit::getCertificationStatus,query.getCertificationStatus())
         .orderByDesc(AgencyCertificationAudit::getId);
        return PageResult.of(PageHelperUtils.selectPage(query,()->baseMapper.selectList(w)),AgencyCertificationAuditResDTO.class);
    }

    @Transactional(rollbackFor=Exception.class)
    public void auditCertification(Long id,CertificationAuditReqDTO request) {
        if(!Integer.valueOf(4).equals(UserContext.currentUser().getUserType())) throw new BadRequestException("需要运营权限");
        if(!Objects.equals(request.getCertificationStatus(),2) && !Objects.equals(request.getCertificationStatus(),3))
            throw new BadRequestException("请选择通过或驳回");
        if(Objects.equals(request.getCertificationStatus(),3) && (request.getRejectReason()==null || request.getRejectReason().isBlank()))
            throw new BadRequestException("请填写驳回原因");
        AgencyCertificationAudit application=getById(id);
        if(application==null) throw new BadRequestException("认证申请不存在");
        lockProvider(application.getServeProviderId());
        application=lambdaQuery().eq(AgencyCertificationAudit::getId,id).last("FOR UPDATE").one();
        if(!Objects.equals(application.getAuditStatus(),0)) throw new BadRequestException("申请已审核，请勿重复操作");
        AgencyCertificationAudit latest=lambdaQuery().eq(AgencyCertificationAudit::getServeProviderId,application.getServeProviderId())
                .orderByDesc(AgencyCertificationAudit::getId).last("LIMIT 1").one();
        if(!id.equals(latest.getId())) throw new BadRequestException("仅可审核最新申请");
        application.setAuditStatus(1); application.setCertificationStatus(request.getCertificationStatus());
        application.setRejectReason(Objects.equals(request.getCertificationStatus(),3)?request.getRejectReason():"");
        application.setAuditorId(UserContext.currentUserId()); application.setAuditorName(UserContext.currentUser().getName());
        application.setAuditTime(LocalDateTime.now()); updateById(application);
        AgencyCertification current=certificationMapper.selectById(application.getServeProviderId());
        current.setCertificationStatus(request.getCertificationStatus());
        if(Objects.equals(request.getCertificationStatus(),2)) current.setCertificationTime(LocalDateTime.now());
        certificationMapper.updateById(current);
        if(Objects.equals(request.getCertificationStatus(),2)) {
            jdbc.update("UPDATE serve_provider SET name=? WHERE id=?",application.getName(),application.getServeProviderId());
        }
    }
}
