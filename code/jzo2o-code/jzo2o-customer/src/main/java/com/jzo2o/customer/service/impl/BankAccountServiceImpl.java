package com.jzo2o.customer.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.jzo2o.customer.mapper.BankAccountMapper;
import com.jzo2o.customer.model.domain.BankAccount;
import com.jzo2o.customer.model.dto.request.BankAccountUpsertReqDTO;
import com.jzo2o.customer.model.dto.response.BankAccountResDTO;
import com.jzo2o.common.expcetions.BadRequestException;
import com.jzo2o.mvc.utils.UserContext;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import javax.annotation.Resource;
import org.springframework.jdbc.core.JdbcTemplate;

@Service
public class BankAccountServiceImpl extends ServiceImpl<BankAccountMapper, BankAccount> implements com.jzo2o.customer.service.IBankAccountService {
    @Resource private JdbcTemplate jdbc;
    @Resource private ImageReferenceService images;

    @Transactional(rollbackFor=Exception.class)
    public void upsert(BankAccountUpsertReqDTO request) {
        Long id=UserContext.currentUserId();
        Integer type=UserContext.currentUser().getUserType();
        if(type==null || (type!=2 && type!=3)) throw new BadRequestException("仅服务人员和机构可以设置银行账户");
        if(jdbc.queryForList("SELECT id FROM serve_provider WHERE id=? AND type=? FOR UPDATE",id,type).isEmpty())
            throw new BadRequestException("服务人员或机构不存在");
        BankAccount account=BeanUtil.toBean(request,BankAccount.class);
        account.setId(id); account.setType(type);
        account.setAccountCertification(images.reference(account.getAccountCertification()));
        saveOrUpdate(account);
    }

    public BankAccountResDTO current() {
        BankAccount account=getById(UserContext.currentUserId());
        return account==null?new BankAccountResDTO():BeanUtil.toBean(account,BankAccountResDTO.class);
    }
}
