package com.jzo2o.foundations.config;

import com.jzo2o.common.utils.JwtTool;
import com.jzo2o.foundations.properties.ApplicaitonProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.PropertySource;
import org.springframework.beans.factory.annotation.Value;

import javax.annotation.Resource;

/**
 * @author itcast
 */
@Configuration
@PropertySource(value = "file:${user.dir}/.runtime/course-idea.properties", ignoreResourceNotFound = true, encoding = "UTF-8")
public class JwtConfiguration {

    @Resource
    private ApplicaitonProperties applicaitonProperties;

    @Bean
    public JwtTool jwtTool(@Value("${COURSE_OPERATION_JWT_KEY:}") String operationKey) {
        // Local signing must use the same operation key as gateway verification.
        return new JwtTool(operationKey.isBlank() ? applicaitonProperties.getJwtKey() : operationKey);
    }
}
