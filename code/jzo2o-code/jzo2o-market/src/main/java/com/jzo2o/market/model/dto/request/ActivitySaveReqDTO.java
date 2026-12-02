package com.jzo2o.market.model.dto.request;

import com.jzo2o.common.expcetions.BadRequestException;
import com.jzo2o.common.utils.DateUtils;
import com.jzo2o.common.utils.ObjectUtils;
import com.jzo2o.market.enums.ActivityTypeEnum;
import io.swagger.annotations.ApiModel;
import io.swagger.annotations.ApiModelProperty;
import lombok.Data;
import org.checkerframework.checker.units.qual.Length;
import org.springframework.validation.annotation.Validated;

import javax.validation.constraints.Max;
import javax.validation.constraints.Min;
import javax.validation.constraints.NotNull;
import javax.validation.constraints.NotBlank;
import javax.validation.constraints.Size;
import java.math.BigDecimal;
import java.time.LocalDateTime;

@Data
@ApiModel("活动保存请求模型")
@Validated
public class ActivitySaveReqDTO {
    @ApiModelProperty(value = "活动id,新增时不填，修改时必填",required = false)
    private Long id;

    @ApiModelProperty(value = "活动名称",required = true)
    @Size(max = 20, message = "活动名称超出20个字符无法输入")
    @NotBlank(message = "活动名称为空，请输入活动名称")
    private String name;

    @ApiModelProperty(value = "优惠券类型，1：满减，2：折扣",required = true)
    private Integer type;
    @ApiModelProperty(value = "满减限额，0：表示无门槛，其他值：最低消费金额")
    @Min(value = 0, message = "满额限制请输入大于/等于 0的整数")
    @NotNull(message = "满额限制为空，请输入满额限制")
    private BigDecimal amountCondition;

    @ApiModelProperty(value = "折扣率，折扣类型的折扣率，例如：8,打8折, type为2时必填",required = false)
    private Integer discountRate;

    @ApiModelProperty(value = "优惠金额，满减或无门槛的优惠金额",required = true)
    private BigDecimal discountAmount;

    @ApiModelProperty(value = "发放开始时间",required = true)
    @NotNull(message = "发放时间为空，请输入发放时间")
    private LocalDateTime distributeStartTime;
    @NotNull(message = "发放时间为空，请输入发放时间")
    @ApiModelProperty(value = "发放结束时间",required = true)
    private LocalDateTime distributeEndTime;

    @ApiModelProperty(value = "发放数量，0：表示无限量，其他正数表示最大发放量",required = false)
    private Integer totalNum = 0;

    @ApiModelProperty(value = "有效期天数",required = true)
    @NotNull(message = "使用期限请输入大于0的整数")
    @Min(value = 1, message = "使用期限请输入大于0的整数")
    private Integer validityDays;

    public void check() {
        check(DateUtils.now());
    }

    public void check(LocalDateTime now) {
        if (name == null || name.isBlank() || name.length() > 20) {
            throw new BadRequestException("活动名称不能为空且不能超过20个字符");
        }
        if (amountCondition == null || amountCondition.signum() < 0 || amountCondition.scale() > 2
                || amountCondition.compareTo(new BigDecimal("99999999.99")) > 0) {
            throw new BadRequestException("满额限制必须为有效的非负金额，最多两位小数");
        }
        if (validityDays == null || validityDays < 1 || validityDays > 3650
                || totalNum == null || totalNum < 0) {
            throw new BadRequestException("有效期须为1至3650天，发放数量不能为负数");
        }
        if (Integer.valueOf(1).equals(type)) {
            // 满减
            //discountAmount字段不能为空，且值为正数
            if(ObjectUtils.isNull(discountAmount)) {
                throw new BadRequestException("折扣金额为空，请输入折扣金额");
            }else if(discountAmount.compareTo(BigDecimal.ZERO) <= 0 || discountAmount.scale() > 2
                    || discountAmount.compareTo(new BigDecimal("99999999.99")) > 0){
                throw new BadRequestException("折扣金额请输入大于0的整数");
            }
        }else if(Integer.valueOf(2).equals(type)) {
            // 折扣
            if(ObjectUtils.isNull(discountRate)) {
                throw new BadRequestException("折扣比例为空，请输入折扣比例");
            }else if(discountRate < 1 || discountRate > 9) {
                throw new BadRequestException("折扣比例请输入1至9的整数，例如8表示8折");
            }
        }else {
            throw new BadRequestException("优惠券类型不存在");
        }
        // 发放时间
        if (distributeStartTime == null || distributeEndTime == null) {
            throw new BadRequestException("发放开始和结束时间不能为空");
        }
        if(!distributeStartTime.isBefore(distributeEndTime)){
            throw new BadRequestException("结束时间不能早于开始时间");
        }
        if(!distributeEndTime.isAfter(now)) {
            throw new BadRequestException("发放时间已过期");
        }
    }

}
