package com.jzo2o.trade.handler.alipay;

import cn.hutool.core.convert.Convert;
import cn.hutool.core.util.StrUtil;
import cn.hutool.json.JSONUtil;
import com.alipay.easysdk.factory.Factory;
import com.alipay.easysdk.kernel.Config;
import com.alipay.easysdk.kernel.util.ResponseChecker;
import com.alipay.easysdk.payment.common.models.AlipayTradeCloseResponse;
import com.alipay.easysdk.payment.common.models.AlipayTradeFastpayRefundQueryResponse;
import com.alipay.easysdk.payment.common.models.AlipayTradeQueryResponse;
import com.alipay.easysdk.payment.common.models.AlipayTradeRefundResponse;
import com.jzo2o.common.constants.ErrorInfo;
import com.jzo2o.common.expcetions.CommonException;
import com.jzo2o.trade.annotation.PayChannel;
import com.jzo2o.trade.constant.TradingConstant;
import com.jzo2o.api.trade.enums.PayChannelEnum;
import com.jzo2o.trade.enums.RefundStatusEnum;
import com.jzo2o.trade.enums.TradingEnum;
import com.jzo2o.trade.enums.TradingStateEnum;
import com.jzo2o.trade.handler.BasicPayHandler;
import com.jzo2o.trade.model.domain.RefundRecord;
import com.jzo2o.trade.model.domain.Trading;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import java.math.BigDecimal;

/**
 * 支付宝基础支付功能的实现
 *
 * @author zzj
 * @version 1.0
 */
@Slf4j
@Component("aliBasicPayHandler")
@PayChannel(type = PayChannelEnum.ALI_PAY)
public class AliBasicPayHandler implements BasicPayHandler {

    @Override
    public Boolean queryTrading(Trading trading) throws CommonException {
        AlipayTradeQueryResponse queryResponse;
        try {
            queryResponse = requestQuery(trading);
        } catch (CommonException e) {
            throw e;
        } catch (Exception e) {
            log.warn("支付宝查单请求失败: tradingOrderNo={}, errorType={}",
                    trading.getTradingOrderNo(), e.getClass().getSimpleName());
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED, TradingEnum.NATIVE_QUERY_FAIL.getValue());
        }

        // Pre-created QR codes can be absent from trade.query until the buyer scans.
        // This response means unpaid, never a successful payment or a closed order.
        if ("40004".equals(queryResponse.getCode())
                && "ACQ.TRADE_NOT_EXIST".equals(queryResponse.getSubCode())) {
            return false;
        }
        if (!ResponseChecker.success(queryResponse)) {
            log.warn("支付宝查单未成功: tradingOrderNo={}, code={}, subCode={}",
                    trading.getTradingOrderNo(), queryResponse.getCode(), queryResponse.getSubCode());
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED, TradingEnum.NATIVE_QUERY_FAIL.getValue());
        }

        // Verify provider identity and amount before accepting a terminal state.
        boolean amountMatches;
        try {
            amountMatches = trading.getTradingAmount() != null
                    && new BigDecimal(queryResponse.getTotalAmount()).compareTo(trading.getTradingAmount()) == 0;
        } catch (RuntimeException e) {
            amountMatches = false;
        }
        boolean paid = StrUtil.equalsAny(queryResponse.getTradeStatus(),
                TradingConstant.ALI_TRADE_SUCCESS, TradingConstant.ALI_TRADE_FINISHED);
        if (!String.valueOf(trading.getTradingOrderNo()).equals(queryResponse.getOutTradeNo())
                || !amountMatches || (paid && StrUtil.isBlank(queryResponse.getTradeNo()))) {
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED, "支付宝查单的订单号、金额或支付流水校验失败");
        }

        trading.setTransactionId(queryResponse.getTradeNo());
        trading.setResultCode(queryResponse.getSubCode());
        trading.setResultMsg(queryResponse.getSubMsg());
        trading.setResultJson(JSONUtil.toJsonStr(queryResponse));

        if (StrUtil.equals(TradingConstant.ALI_TRADE_CLOSED, queryResponse.getTradeStatus())) {
            trading.setTradingState(TradingStateEnum.QXDD);
            return true;
        }
        if (paid) {
            trading.setTradingState(TradingStateEnum.YJS);
            return true;
        }
        return false;
    }

    protected AlipayTradeQueryResponse requestQuery(Trading trading) throws Exception {
        Config config = AlipayConfig.getConfig(trading.getEnterpriseId());
        Factory.setOptions(config);
        return Factory.Payment.Common().query(String.valueOf(trading.getTradingOrderNo()));
    }

    @Override
    public Boolean closeTrading(Trading trading) throws CommonException {
        //查询配置
        Config config = AlipayConfig.getConfig(trading.getEnterpriseId());
        //Factory使用配置
        Factory.setOptions(config);
        try {
            //调用支付宝API：通用查询支付情况
            AlipayTradeCloseResponse closeResponse = Factory
                    .Payment
                    .Common()
                    .close(String.valueOf(trading.getTradingOrderNo()));
            boolean success = ResponseChecker.success(closeResponse);
            if (success) {
                trading.setTradingState(TradingStateEnum.QXDD);
                return true;
            }
            return false;
        } catch (Exception e) {
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED, TradingEnum.CLOSE_FAIL.getValue());
        }
    }

    @Override
    public Boolean refundTrading(RefundRecord refundRecord) throws CommonException {
        //查询配置
        Config config = AlipayConfig.getConfig(refundRecord.getEnterpriseId());
        //Factory使用配置
        Factory.setOptions(config);
        //调用支付宝API：通用查询支付情况
        AlipayTradeRefundResponse refundResponse;
        try {
            // 支付宝easy sdk
            refundResponse = Factory
                    .Payment
                    .Common()
                    //扩展参数：退款单号
                    .optional("out_request_no", refundRecord.getRefundNo())
                    .refund(Convert.toStr(refundRecord.getTradingOrderNo()),
                            Convert.toStr(refundRecord.getRefundAmount()));
        } catch (Exception e) {
            String msg = StrUtil.format("调用支付宝退款接口出错！refundRecord = {}", refundRecord);
            log.error(msg, e);
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED, msg);
        }
        refundRecord.setRefundId(null);
        refundRecord.setRefundCode(refundResponse.getSubCode());
        refundRecord.setRefundMsg(JSONUtil.toJsonStr(refundResponse));
        boolean success = ResponseChecker.success(refundResponse);
        if (success) {
            refundRecord.setRefundStatus(RefundStatusEnum.SUCCESS);
            return true;
        }
        throw new CommonException(ErrorInfo.Code.TRADE_FAILED, TradingEnum.NATIVE_REFUND_FAIL.getValue());
    }

    @Override
    public Boolean queryRefundTrading(RefundRecord refundRecord) throws CommonException {
        //查询配置
        Config config = AlipayConfig.getConfig(refundRecord.getEnterpriseId());
        //Factory使用配置
        Factory.setOptions(config);
        AlipayTradeFastpayRefundQueryResponse response;
        try {
            response = Factory.Payment.Common().queryRefund(
                    Convert.toStr(refundRecord.getTradingOrderNo()),
                    Convert.toStr(refundRecord.getRefundNo()));
        } catch (Exception e) {
            log.error("调用支付宝查询退款接口出错！refundRecord = {}", refundRecord, e);
            throw new CommonException(ErrorInfo.Code.TRADE_FAILED, TradingEnum.NATIVE_REFUND_FAIL.getValue());
        }

        refundRecord.setRefundCode(response.getSubCode());
        refundRecord.setRefundMsg(JSONUtil.toJsonStr(response));
        boolean success = ResponseChecker.success(response);
        if (success) {
            refundRecord.setRefundStatus(RefundStatusEnum.SUCCESS);
            return true;
        }
        throw new CommonException(ErrorInfo.Code.TRADE_FAILED, TradingEnum.NATIVE_REFUND_FAIL.getValue());
    }

}
