package com.jzo2o.publics.controller.inner;
import com.jzo2o.api.publics.StorageApi;
import com.jzo2o.thirdparty.ali.AliOssStorageServiceImpl;
import org.springframework.web.bind.annotation.*;
import javax.annotation.Resource;
import java.util.*;
import java.util.stream.Collectors;
@RestController
@RequestMapping("/inner/storage")
public class InnerStorageController implements StorageApi {
    @Resource private AliOssStorageServiceImpl storage;
    @PostMapping("/references") public List<String> references(@RequestBody List<String> references) {
        if(references.size()>1000)throw new IllegalArgumentException("图片数量过多");
        return references.stream().map(storage::reference).collect(Collectors.toList());
    }
    @PostMapping("/refresh") public List<String> refresh(@RequestBody List<String> references) {
        if(references.size()>1000)throw new IllegalArgumentException("图片数量过多");
        return references.stream().map(storage::refresh).collect(Collectors.toList());
    }
}
