package com.jzo2o.orders.core;

import java.util.Map;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.web.server.ResponseStatusException;

@RestControllerAdvice
public class ApiErrors {
    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<?> business(ResponseStatusException e,javax.servlet.http.HttpServletRequest request) {String message=e.getReason()==null?"request rejected":e.getReason();return ResponseEntity.status(e.getStatus()).body(CourseIdentity.path(request.getRequestURI())?Map.of("code",e.getStatus().value(),"msg",message):Map.of("error",message)); }
    @ExceptionHandler(IllegalArgumentException.class)
    ResponseEntity<?> invalid(IllegalArgumentException e) { return ResponseEntity.badRequest().body(Map.of("error",e.getMessage())); }
    @ExceptionHandler(DuplicateKeyException.class)
    ResponseEntity<?> conflict(DuplicateKeyException e) { return ResponseEntity.status(409).body(Map.of("error","conflicting request")); }
    @ExceptionHandler(org.springframework.web.bind.MethodArgumentNotValidException.class)
    ResponseEntity<?> validation(org.springframework.web.bind.MethodArgumentNotValidException e) {
        String message=e.getBindingResult().getAllErrors().isEmpty()?"请求参数不合法":e.getBindingResult().getAllErrors().get(0).getDefaultMessage();
        return ResponseEntity.badRequest().body(Map.of("code",400,"msg",message==null?"请求参数不合法":message));
    }
    @ExceptionHandler(org.springframework.http.converter.HttpMessageNotReadableException.class)
    ResponseEntity<?> unreadable(org.springframework.http.converter.HttpMessageNotReadableException e) {
        return ResponseEntity.badRequest().body(Map.of("code",400,"msg","请求内容格式有误，请检查预约时间、编号和购买数量"));
    }
}
