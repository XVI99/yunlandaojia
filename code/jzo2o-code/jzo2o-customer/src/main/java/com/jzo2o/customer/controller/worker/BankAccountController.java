package com.jzo2o.customer.controller.worker;
import com.jzo2o.customer.service.IBankAccountService;
import com.jzo2o.customer.model.dto.request.BankAccountUpsertReqDTO;
import com.jzo2o.customer.model.dto.response.BankAccountResDTO;
import org.springframework.web.bind.annotation.*;
import javax.validation.Valid;
import javax.annotation.Resource;
@RestController("workerBankAccountController")
@RequestMapping("/worker/bank-account")
public class BankAccountController {
    @Resource private IBankAccountService service;
    @PostMapping public void upsert(@RequestBody @Valid BankAccountUpsertReqDTO request) {service.upsert(request);}
    @GetMapping("/currentUserBankAccount") public BankAccountResDTO current() {return service.current();}
}
