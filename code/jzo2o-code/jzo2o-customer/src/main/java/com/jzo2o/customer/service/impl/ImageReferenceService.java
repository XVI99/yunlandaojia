package com.jzo2o.customer.service.impl;
import com.jzo2o.api.publics.StorageApi;
import org.springframework.stereotype.Service;
import javax.annotation.Resource;
import java.util.Collections;
@Service
public class ImageReferenceService {
    @Resource private StorageApi storage;
    public String reference(String value) {
        if(value==null || !value.contains("/publics/storage/preview/"))return value;
        return storage.references(Collections.singletonList(value)).get(0);
    }
}
