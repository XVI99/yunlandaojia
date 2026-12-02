package com.jzo2o.publics.controller.outer;

import com.jzo2o.publics.model.dto.response.StorageUploadResDTO;
import com.jzo2o.thirdparty.core.storage.StorageService;
import io.swagger.annotations.Api;
import io.swagger.annotations.ApiOperation;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import javax.annotation.Resource;
import java.io.ByteArrayInputStream;
import java.io.IOException;

/**
 * @author itcast
 */
@Slf4j
@RestController
@RequestMapping("/storage")
@Api(tags = "存储相关接口")
public class StorageController {
    @Resource
    private StorageService storageService;

    @ApiOperation(value = "文件上传")
    @PostMapping("/upload")
    public StorageUploadResDTO upload(@RequestPart("file") MultipartFile file) {
        //获得文件扩展名
        String originalFilename = file.getOriginalFilename();
        if (file.isEmpty() || file.getSize()>5*1024*1024 || originalFilename==null || originalFilename.lastIndexOf('.')<0)
            throw new com.jzo2o.common.expcetions.BadRequestException("请选择不超过5MB的图片");
        String extension = originalFilename.substring(originalFilename.lastIndexOf("."));
        if (!java.util.Arrays.asList(".png",".jpg",".jpeg",".webp").contains(extension.toLowerCase(java.util.Locale.ROOT)))
            throw new com.jzo2o.common.expcetions.BadRequestException("仅支持图片文件");
        String url = null;
        try {
            url = storageService.upload(extension, new ByteArrayInputStream(file.getBytes()));
        } catch (IOException e) {
            throw new com.jzo2o.common.expcetions.BadRequestException("图片读取失败");
        }
        return new StorageUploadResDTO(url);
    }
}
