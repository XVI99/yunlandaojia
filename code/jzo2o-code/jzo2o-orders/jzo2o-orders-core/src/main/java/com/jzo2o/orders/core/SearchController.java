package com.jzo2o.orders.core;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.*;
@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="app.runtime-role",havingValue="fulfillment",matchIfMissing=true)
@RestController
public class SearchController {
    private final SearchSyncService search;private final boolean faults;
    SearchController(SearchSyncService search,@Value("${app.faults-enabled}")boolean faults){this.search=search;this.faults=faults;}
    @GetMapping("/foundations/customer/serve/search") public Object search(@RequestParam Map<String,String> query){return CourseController.ok(((Map<?,?>)search.search(query)).get("list"));}
    @GetMapping("/foundations/customer/serve/search/page") public Object page(@RequestParam Map<String,String> query){return CourseController.ok(search.search(query));}
    @PostMapping("/internal/search/{id}/reindex") public Object compensate(@PathVariable String id){return search.compensate(id);}
    @PostMapping("/internal/search/experiments/{id}") public Object test(@PathVariable String id,@RequestBody Map<String,Object> doc){if(!faults||!id.startsWith("lab-"))throw OrderService.reject(org.springframework.http.HttpStatus.FORBIDDEN,"experiment disabled");search.upsert(id,doc);return Map.of("updated",true);}
}
