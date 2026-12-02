package com.jzo2o.market.config;
import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.mvc.model.Result;
import javax.servlet.http.HttpServletResponse;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.web.bind.annotation.*;
@RestControllerAdvice(basePackages={"com.jzo2o.market.controller.consumer","com.jzo2o.market.controller.inner"})
@Order(Ordered.HIGHEST_PRECEDENCE)
public class ClaimExceptionAdvice {
    @ExceptionHandler(CommonException.class)
    public Result<?> business(CommonException e,HttpServletResponse response){
        response.setStatus(e.getCode());response.setHeader("Processed-Mark","1");
        return Result.error(e.getCode(),e.getMessage());
    }
    @ExceptionHandler({org.springframework.web.bind.MethodArgumentNotValidException.class,
        org.springframework.http.converter.HttpMessageNotReadableException.class,
        org.springframework.web.method.annotation.MethodArgumentTypeMismatchException.class})
    public Result<?> invalid(Exception e,HttpServletResponse response){
        response.setStatus(400);response.setHeader("Processed-Mark","1");return Result.error(400,"请求参数无效");
    }
}
