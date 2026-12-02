package com.jzo2o.orders.manager.service;

import com.jzo2o.orders.core.CourseIdentity;
import com.jzo2o.orders.manager.model.dto.request.PlaceOrderReqDTO;
import com.jzo2o.orders.manager.model.dto.response.PlaceOrderResDTO;

/**
 * <p>
 * 下单服务类
 * </p>
 *
 * @author itcast
 * @since 2023-07-10
 */
public interface IOrdersCreateService {
    PlaceOrderResDTO placeOrder(PlaceOrderReqDTO input, CourseIdentity.Identity actor, String requestKey);
    Object getAvailableCoupons(Long serveId, Integer purNum, CourseIdentity.Identity actor);
}
