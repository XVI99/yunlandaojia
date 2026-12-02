package com.jzo2o.orders.manager.service.impl;

import cn.hutool.core.bean.BeanUtil;
import cn.hutool.json.JSONUtil;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.metadata.OrderItem;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.jzo2o.api.orders.dto.response.OrderResDTO;
import com.jzo2o.api.orders.dto.response.OrderSimpleResDTO;
import com.jzo2o.common.enums.EnableStatusEnum;
import com.jzo2o.common.utils.ObjectUtils;
import com.jzo2o.orders.base.mapper.OrdersMapper;
import com.jzo2o.orders.base.model.domain.Orders;
import com.jzo2o.orders.base.model.dto.OrderSnapshotDTO;
import com.jzo2o.orders.manager.service.IOrdersManagerService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static com.jzo2o.orders.base.constants.FieldConstants.SORT_BY;

/**
 * <p>
 * 订单表 服务实现类
 * </p>
 *
 * @author itcast
 * @since 2023-07-10
 */
@Slf4j
@Service
public class OrdersManagerServiceImpl extends ServiceImpl<OrdersMapper, Orders> implements IOrdersManagerService {
    @org.springframework.beans.factory.annotation.Autowired private com.jzo2o.orders.base.config.OrderStateMachine orderStateMachine;
    @org.springframework.beans.factory.annotation.Autowired private com.jzo2o.redis.helper.CacheHelper cacheHelper;

    @Override
    public List<Orders> batchQuery(List<Long> ids) {
        LambdaQueryWrapper<Orders> queryWrapper = Wrappers.<Orders>lambdaQuery().in(Orders::getId, ids).ge(Orders::getUserId, 0);
        return baseMapper.selectList(queryWrapper);
    }

    @Override
    public Orders queryById(Long id) {
        return baseMapper.selectById(id);
    }

    /**
     * 滚动分页查询
     *
     * @param currentUserId 当前用户id
     * @param ordersStatus  订单状态，0：待支付，100：派单中，200：待服务，300：服务中，400：待评价，500：订单完成，600：已取消，700：已关闭
     * @param sortBy        排序字段
     * @return 订单列表
     */
    @Override
    public List<OrderSimpleResDTO> consumerQueryList(Long currentUserId, Integer ordersStatus, Long sortBy) {
        List<Orders> ids=lambdaQuery().select(Orders::getId)
                .eq(Orders::getUserId,currentUserId).eq(Orders::getDisplay,1)
                .eq(ordersStatus!=null,Orders::getOrdersStatus,ordersStatus)
                .lt(sortBy!=null,Orders::getSortBy,sortBy).orderByDesc(Orders::getSortBy).last("limit 10").list();
        if(ids.isEmpty())return List.of();
        List<Long> orderIds=ids.stream().map(Orders::getId).collect(java.util.stream.Collectors.toList());
        return cacheHelper.batchGet("ORDERS:PAGE_QUERY:PAGE_"+currentUserId,orderIds,(missing,clazz)->{
            List<Orders> found=baseMapper.selectBatchIds(missing);
            return found.stream().collect(java.util.stream.Collectors.toMap(Orders::getId,o->BeanUtil.toBean(o,OrderSimpleResDTO.class)));
        },OrderSimpleResDTO.class,600L);
    }
    /**
     * 根据订单id查询
     *
     * @param id 订单id
     * @return 订单详情
     */
    @Override
    public OrderResDTO getDetail(Long id) {
        String data=orderStateMachine.getCurrentSnapshotCache(id.toString());
        if(data==null)throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.NOT_FOUND,"订单不存在");
        OrderResDTO result=BeanUtil.toBean(cn.hutool.json.JSONUtil.toBean(data,OrderSnapshotDTO.class),OrderResDTO.class);
        if(result.getCreateTime()!=null){
            result.setPaymentTimeout(result.getCreateTime().plusMinutes(15));
            result.setPaymentRemainingSeconds(result.getOrdersStatus()==0?Math.max(0L,java.time.Duration.between(java.time.LocalDateTime.now(),result.getPaymentTimeout()).getSeconds()):0L);
        }
        return result;
    }

    /**
     * 订单评价
     *
     * @param ordersId 订单id
     */
    @Override
    @Transactional
    public void evaluationOrder(Long ordersId) {
//        //查询订单详情
//        Orders orders = queryById(ordersId);
//
//        //构建订单快照
//        OrderSnapshotDTO orderSnapshotDTO = OrderSnapshotDTO.builder()
//                .evaluationTime(LocalDateTime.now())
//                .build();
//
//        //订单状态变更
//        orderStateMachine.changeStatus(orders.getUserId(), orders.getId().toString(), OrderStatusChangeEventEnum.EVALUATE, orderSnapshotDTO);
    }

}
