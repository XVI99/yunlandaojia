package com.jzo2o.market.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.jzo2o.common.expcetions.ForbiddenOperationException;
import com.jzo2o.common.model.PageResult;
import com.jzo2o.common.utils.BeanUtils;
import com.jzo2o.market.mapper.*;
import com.jzo2o.market.model.domain.*;
import com.jzo2o.market.model.dto.request.*;
import com.jzo2o.market.model.dto.response.*;
import com.jzo2o.market.service.IActivityService;
import com.jzo2o.market.utils.MarketPaging;
import java.time.LocalDateTime;
import java.util.*;
import java.util.stream.Collectors;
import javax.annotation.Resource;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ActivityServiceImpl extends ServiceImpl<ActivityMapper, Activity> implements IActivityService {
    @Resource private CouponMapper couponMapper;
    @Resource private CouponWriteOffMapper couponWriteOffMapper;
    @Resource private com.jzo2o.market.service.ActivityCache cache;

    @Override public void preHeat(){cache.preHeat();}
    @Override public List<SeizeCouponInfoResDTO> queryForListFromCache(Integer tabType){return cache.list(tabType==null?1:tabType);}

    /**
     * 新增或修改一个优惠券活动。
     *
     * <p>按照课程的三个步骤阅读：校验参数、转换实体并设置默认值、保存活动。
     * 当前实现还补充了折扣单位转换，以及修改活动时的状态、时间和领取记录检查。
     * dto.id 为空表示新增；不为空表示修改对应活动。
     *
     * @param dto 运营端提交的活动名称、优惠规则、发放数量和发放时间等参数
     */
    @Override
    // 经 Spring 事务代理调用时开启或加入本地数据库事务。
    // Exception 及其子类向外抛出时触发回滚，修改分支取得的数据库锁也在事务结束时释放。
    @Transactional(rollbackFor = Exception.class)
    public void saveOrUpdateActivity(ActivitySaveReqDTO dto) {
        // 0. 校验参数，对应课程中的 dto.check()。
        // baseMapper 是父类 ServiceImpl 提供的 ActivityMapper。
        // databaseTime() 执行 SELECT NOW()，以数据库时间作为本次活动时间检查的基准。
        LocalDateTime now = baseMapper.databaseTime();

        // 检查名称、优惠券类型、金额精度、折扣范围、数量和有效期等业务规则。
        // 时间方面要求：发放开始时间早于结束时间，且结束时间晚于 now。
        // 这里尚未检查“旧活动能不能修改”，旧活动的状态检查在下面的修改分支中完成。
        dto.check(now);

        // 1. 将请求 DTO 转换为数据库实体，对应课程中的 BeanUtil.copyProperties(...)。
        // DTO 表示请求参数，Activity 表示 activity 表中的一条记录。
        // 此处只是复制属性、构造 Java 对象，还没有执行 INSERT 或 UPDATE。
        Activity activity = BeanUtils.copyBean(dto, Activity.class);

        // type：1 为满减券，2 为折扣券；前面的 check 已验证类型和对应优惠参数。
        // 接口用 8 表示八折，数据库和 CouponUtils 用 80 表示支付原价的 80%。
        // 因此折扣券需要乘以 10：8 -> 80；例如原价 100 元，八折应付 100 * 80 / 100 = 80 元。
        // 满减券不使用折扣率，将本次待保存实体中的折扣率设为 0。
        activity.setDiscountRate(dto.getType() == 2 ? dto.getDiscountRate() * 10 : 0);

        // 满减券保存固定优惠金额，例如“满 100 减 20”中的 20。
        // 折扣券在本次实体中将这个字段设为 null；修改时是否把 null 写入数据库，取决于字段更新策略。
        activity.setDiscountAmount(dto.getType() == 1 ? dto.getDiscountAmount() : null);

        // 去掉活动名称首尾的空白，例如“ 春节活动 ”保存为“春节活动”。
        activity.setName(dto.getName().trim());

        // status=1 表示待生效，对应课程中的 NO_DISTRIBUTE.getStatus()。
        // stockNum 初始等于 totalNum；totalNum=0 在本项目中表示不限量。
        // 修改时也会准备这个库存值，所以必须通过后面的“尚未开始、没有领取记录”检查，才能真正更新。
        activity.setStatus(1).setStockNum(dto.getTotalNum()).setUpdateTime(now);

        // 记录当前操作人的用户 ID，用于追溯由谁新增或修改了活动。
        activity.setUpdateBy(com.jzo2o.mvc.utils.UserContext.currentUserId());

        // 2. 保存活动，对应课程中的 this.saveOrUpdate(activity)。
        // 这里显式区分新增和修改，便于在修改前执行额外检查。
        if (dto.getId() == null) {
            // 2.1 新增：没有活动 ID，补充创建时间、创建人和未删除标记。
            // isDeleted=0 表示记录正常存在；逻辑删除使用 1。
            activity.setCreateTime(now).setIsDeleted(0)
                .setCreateBy(com.jzo2o.mvc.utils.UserContext.currentUserId());

            // save 是继承的 MyBatis-Plus 方法，负责插入 activity 表。
            // 返回 false 时显式抛出异常，让请求失败并触发事务回滚。
            if (!save(activity)) {
                throw new IllegalStateException("活动新增失败");
            }
        } else {
            // 2.2 修改：先读取数据库中的旧活动，而不是直接相信前端提交的 ID 和状态。
            // lockById 的 SQL 为 SELECT ... WHERE id=? AND is_deleted=0 FOR UPDATE。
            // 查到记录后加数据库行锁；其他事务若要更新同一行或取得冲突锁，需要等待。
            // 普通查询仍可能读取到数据；行锁也不会自动保护 Redis 库存或其他表中的记录。
            Activity old = baseMapper.lockById(dto.getId());

            // 取得行锁可能等待了一段时间，再读一次数据库时间并重新校验请求。
            // 例如第一次校验时活动还没结束，等锁后已经结束，就应拒绝这次修改。
            now = baseMapper.databaseTime();
            dto.check(now);

            // 以下任意一种情况都不能修改：
            // ① old == null：活动不存在或已被逻辑删除。
            // ② status != 1：活动已不处于待生效状态。
            // ③ 开始时间不晚于当前时间：活动已经开始，即使定时任务还没更新状态，也不能修改。
            // || 会从左到右短路判断，old 为 null 时不会继续调用 old.getStatus()。
            if (old == null || old.getStatus() != 1 || !old.getDistributeStartTime().isAfter(now)) {
                throw new ForbiddenOperationException("只允许修改尚未开始的待生效活动");
            }

            // 继续检查当前查询可见的、未删除的用户领券记录。
            // 语义相当于：SELECT COUNT(*) FROM coupon WHERE activity_id=? AND is_deleted=0。
            // 已经有人领券时，不能修改活动规则或重新初始化库存。
            // 例如总量 100、已领 20、剩余 80，直接重设 stockNum=totalNum 会把剩余库存变回 100。
            // 这是活动修改入口的保护；领取链路本身仍需独立处理库存、限领和异步落库。
            if (couponMapper.selectCount(new LambdaQueryWrapper<Coupon>()
                    .eq(Coupon::getActivityId, dto.getId()).eq(Coupon::getIsDeleted, 0)) > 0) {
                throw new ForbiddenOperationException("已有领取记录，不能修改活动规则");
            }

            // 所有修改条件满足后，才根据 activity.id 更新活动记录。
            // 更新失败则抛出异常，不把失败操作当作保存成功返回。
            if (!updateById(activity)) {
                throw new IllegalStateException("活动修改失败");
            }
        }
    }

    @Override
    public PageResult<ActivityInfoResDTO> findByPage(ActivityQueryForPageReqDTO dto) {
        Page<Activity> page = MarketPaging.page(dto, Activity.class);
        LambdaQueryWrapper<Activity> where = new LambdaQueryWrapper<Activity>()
            .eq(Activity::getIsDeleted, 0)
            .eq(dto.getId() != null, Activity::getId, dto.getId())
            .like(dto.getName() != null && !dto.getName().isBlank(), Activity::getName, dto.getName())
            .eq(dto.getType() != null, Activity::getType, dto.getType())
            .eq(dto.getStatus() != null, Activity::getStatus, dto.getStatus());
        page = this.page(page, where);
        List<Long> ids = page.getRecords().stream().map(Activity::getId).collect(Collectors.toList());
        Map<Long, Integer> receives = new HashMap<>(), uses = new HashMap<>();
        if (!ids.isEmpty()) {
            couponMapper.countByActivityIdList(ids).forEach(c -> receives.put(c.getActivityId(), c.getNum()));
            couponWriteOffMapper.countByActivityIdList(ids).forEach(c -> uses.put(c.getActivityId(), c.getNum()));
        }
        List<ActivityInfoResDTO> rows = page.getRecords().stream()
            .map(a -> view(a, receives.getOrDefault(a.getId(), 0), uses.getOrDefault(a.getId(), 0)))
            .collect(Collectors.toList());
        // Preserve total/pages even when the requested page lies beyond the last page.
        return new PageResult<>(page.getPages(), page.getTotal(), rows);
    }

    private ActivityInfoResDTO view(Activity a, int receive, int used) {
        ActivityInfoResDTO result = BeanUtils.copyBean(a, ActivityInfoResDTO.class);
        if (a.getType() == 2 && a.getDiscountRate() != null) {
            result.setDiscountRate(a.getDiscountRate() / 10);
        }
        result.setReceiveNum(receive);
        result.setWriteOffNum(used);
        return result;
    }

    @Override
    public ActivityInfoResDTO findById(Long id) {
        Activity a = getById(id);
        if (a == null || !Integer.valueOf(0).equals(a.getIsDeleted())) {
            throw new ForbiddenOperationException("当前优惠券活动不存在");
        }
        return view(a, couponMapper.selectCount(new LambdaQueryWrapper<Coupon>()
                .eq(Coupon::getActivityId,id).eq(Coupon::getIsDeleted,0)),
                couponWriteOffMapper.selectCount(new LambdaQueryWrapper<CouponWriteOff>().eq(CouponWriteOff::getActivityId,id)));
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void revoke(Long id) {
        Activity a = baseMapper.lockById(id);
        if (a == null || (a.getStatus() != 1 && a.getStatus() != 2)) {
            throw new ForbiddenOperationException("当前活动状态不允许撤销");
        }
        int updated = baseMapper.revoke(id);
        if (updated != 1) {
            throw new ForbiddenOperationException("活动状态已变更，请刷新后重试");
        }
        // Both writes participate in this transaction; used coupons remain unchanged.
        couponMapper.voidUnused(id);
        cache.disable(id);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void updateStatus() {
        baseMapper.startDue();
        baseMapper.expireDue();
    }
}

