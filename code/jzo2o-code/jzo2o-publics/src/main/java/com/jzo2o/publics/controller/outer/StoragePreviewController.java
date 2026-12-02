package com.jzo2o.publics.controller.outer;
import com.jzo2o.thirdparty.ali.AliOssStorageServiceImpl;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.*;
import javax.annotation.Resource;
@RestController
@RequestMapping("/storage/preview")
public class StoragePreviewController {
    @Resource private AliOssStorageServiceImpl storage;
    @GetMapping("/{key:.+}")
    public ResponseEntity<byte[]> preview(@PathVariable String key,@RequestParam long expires,@RequestParam String signature) {
        byte[] bytes;
        try {bytes=storage.preview(key,expires,signature);}
        catch(SecurityException error) {return ResponseEntity.status(403).header("Cache-Control","no-store").body(new byte[0]);}
        catch(IllegalStateException error) {return ResponseEntity.status(502).header("Cache-Control","no-store").body(new byte[0]);}
        String type=key.endsWith(".png")?"image/png":key.endsWith(".webp")?"image/webp":"image/jpeg";
        return ResponseEntity.ok().contentType(MediaType.parseMediaType(type))
            .header("Cache-Control","private, no-store").header("X-Content-Type-Options","nosniff")
            .header("Referrer-Policy","no-referrer").body(bytes);
    }
}
