package com.jzo2o.gateway.config;

import cn.hutool.extra.spring.SpringUtil;
import com.jzo2o.common.utils.JwtTool;
import com.jzo2o.gateway.properties.ApplicationProperties;
import com.jzo2o.gateway.constants.UserConstants;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.PropertySource;
import org.springframework.beans.factory.annotation.Value;

import javax.annotation.PostConstruct;
import javax.annotation.Resource;
import java.util.Map;

/**
 * 生成多个token解析器
 */
@Configuration
@PropertySource(value = "file:${user.dir}/.runtime/course-idea.properties", ignoreResourceNotFound = true, encoding = "UTF-8")
public class JwtToolConfiguration {

    @Resource
    private ApplicationProperties applicationProperties;

    @Value("${COURSE_OPERATION_JWT_KEY:}")
    private String operationKey;

    /**
     * 初始化JwtTool
     */
    @PostConstruct
    public void initJwtTools() {
        if (!operationKey.isBlank()) {
            applicationProperties.getTokenKey().put("4", operationKey);
        }
        for (Map.Entry<String, String> entry : applicationProperties.getTokenKey().entrySet()) {
            String beanName = UserConstants.JWT_TOKEN_BEAN_NAME + entry.getKey();
            JwtTool jwtTool = new JwtTool(entry.getValue());
            SpringUtil.registerBean(beanName, jwtTool);
        }
    }

}
