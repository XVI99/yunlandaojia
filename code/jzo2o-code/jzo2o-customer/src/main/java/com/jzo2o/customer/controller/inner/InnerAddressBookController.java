package com.jzo2o.customer.controller.inner;

import cn.hutool.core.bean.BeanUtil;
import com.jzo2o.api.customer.AddressBookApi;
import com.jzo2o.api.customer.dto.response.AddressBookResDTO;
import com.jzo2o.customer.model.domain.AddressBook;
import com.jzo2o.customer.service.IAddressBookService;
import com.jzo2o.mvc.utils.UserContext;
import com.jzo2o.common.expcetions.ForbiddenOperationException;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/inner/address-book")
public class InnerAddressBookController implements AddressBookApi {
    private final IAddressBookService addresses;
    public InnerAddressBookController(IAddressBookService addresses) { this.addresses=addresses; }
    @Override
    @GetMapping("/{id}")
    public AddressBookResDTO detail(@PathVariable("id") Long id) {
        AddressBook address = addresses.getById(id);
        if (address==null || Integer.valueOf(1).equals(address.getIsDeleted())) return null;
        if (UserContext.currentUser()==null || !UserContext.currentUserId().equals(address.getUserId())) {
            throw new ForbiddenOperationException("无权查询该地址");
        }
        return BeanUtil.copyProperties(address, AddressBookResDTO.class);
    }
}
