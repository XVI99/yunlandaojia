package com.jzo2o.api.publics;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.*;
import java.util.List;
@FeignClient(contextId="storageApi",value="jzo2o-publics",path="/publics/inner/storage")
public interface StorageApi {
    @PostMapping("/references") List<String> references(@RequestBody List<String> references);
    @PostMapping("/refresh") List<String> refresh(@RequestBody List<String> references);
}
