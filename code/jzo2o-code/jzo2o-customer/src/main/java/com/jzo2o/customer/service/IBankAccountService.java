package com.jzo2o.customer.service;
import com.baomidou.mybatisplus.extension.service.IService;
import com.jzo2o.customer.model.domain.BankAccount;
import com.jzo2o.customer.model.dto.request.BankAccountUpsertReqDTO;
import com.jzo2o.customer.model.dto.response.BankAccountResDTO;
public interface IBankAccountService extends IService<BankAccount> {
    void upsert(BankAccountUpsertReqDTO request);
    BankAccountResDTO current();
}
