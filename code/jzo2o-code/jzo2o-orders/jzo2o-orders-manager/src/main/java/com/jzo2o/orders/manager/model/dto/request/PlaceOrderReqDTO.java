package com.jzo2o.orders.manager.model.dto.request;

import io.swagger.annotations.ApiModel;
import io.swagger.annotations.ApiModelProperty;
import lombok.Data;

import javax.validation.constraints.*;
import com.fasterxml.jackson.annotation.JsonFormat;
import java.time.LocalDateTime;

@ApiModel("下单请求信息")
@Data
public class PlaceOrderReqDTO {
    @ApiModelProperty(value = "服务id",required = true)
    @NotNull(message = "您还未选择服务")
    @Positive
    private Long serveId;

    @ApiModelProperty(value = "预约地址id",required = true)
    @NotNull(message = "您还未选择服务地址")
    @Positive
    private Long addressBookId;

    @ApiModelProperty(value = "购买数量",required = false)
    @Min(1)
    @Max(99)
    private Integer purNum = 1;

    @ApiModelProperty(value = "预约时间",required = true)
    @NotNull(message = "您还未选择预约时间")
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    private LocalDateTime serveStartTime;

    @ApiModelProperty(value = "优惠券id", required = false)
    @Size(max = 36)
    private String couponId;
}
