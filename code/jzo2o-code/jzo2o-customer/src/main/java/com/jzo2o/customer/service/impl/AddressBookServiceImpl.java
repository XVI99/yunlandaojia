package com.jzo2o.customer.service.impl;

import cn.hutool.core.bean.BeanUtil;
import cn.hutool.core.util.ObjectUtil;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.jzo2o.api.customer.dto.response.AddressBookResDTO;
import com.jzo2o.api.publics.MapApi;
import com.jzo2o.api.publics.dto.response.LocationResDTO;
import com.jzo2o.common.model.PageResult;
import com.jzo2o.common.utils.BeanUtils;
import com.jzo2o.common.utils.CollUtils;
import com.jzo2o.common.utils.NumberUtils;
import com.jzo2o.common.utils.StringUtils;
import com.jzo2o.customer.mapper.AddressBookMapper;
import com.jzo2o.customer.model.domain.AddressBook;
import com.jzo2o.customer.model.dto.request.AddressBookPageQueryReqDTO;
import com.jzo2o.customer.model.dto.request.AddressBookUpsertReqDTO;
import com.jzo2o.customer.service.IAddressBookService;
import com.jzo2o.mvc.utils.UserContext;
import com.jzo2o.mysql.utils.PageUtils;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import javax.annotation.Resource;
import java.util.ArrayList;
import java.util.List;

/**
 * <p>
 * 地址薄 服务实现类
 * </p>
 *
 * @author itcast
 * @since 2023-07-06
 */
@Service
public class AddressBookServiceImpl extends ServiceImpl<AddressBookMapper, AddressBook> implements IAddressBookService {

    @Resource
    private MapApi mapApi;
    @Resource private org.springframework.jdbc.core.JdbcTemplate db;
    private void lockUser(){
        Long user=UserContext.currentUserId();
        if(user==null||db.queryForList("SELECT id FROM common_user WHERE id=? AND is_deleted=0 FOR UPDATE",user).isEmpty())throw new com.jzo2o.common.expcetions.ForbiddenOperationException("用户不存在");
    }
    private AddressBook own(Long id){
        AddressBook address=baseMapper.selectById(id);
        if(address==null||Integer.valueOf(1).equals(address.getIsDeleted())||!UserContext.currentUserId().equals(address.getUserId()))throw new com.jzo2o.common.expcetions.ForbiddenOperationException("地址不存在或不属于当前用户");
        return address;
    }
    @Override @Transactional(rollbackFor=Exception.class)
    public void deleteOwned(List<Long> ids){
        if(ids==null||ids.isEmpty())throw new com.jzo2o.common.expcetions.ForbiddenOperationException("请选择地址");
        lockUser();for(Long id:ids)own(id);
        lambdaUpdate().set(AddressBook::getIsDeleted,1).set(AddressBook::getIsDefault,0).eq(AddressBook::getUserId,UserContext.currentUserId()).in(AddressBook::getId,ids).update();
    }
    private void validateLocation(AddressBookUpsertReqDTO dto){
        if(dto.getIsDefault()==null||dto.getIsDefault()<0||dto.getIsDefault()>1)throw new com.jzo2o.common.expcetions.ForbiddenOperationException("默认地址标记须为0或1");
        if(StringUtils.isNotEmpty(dto.getLocation())){
            try{
                String[] pair=dto.getLocation().split(",");
                if(pair.length!=2)throw new IllegalArgumentException();
                double lon=Double.parseDouble(pair[0]),lat=Double.parseDouble(pair[1]);
                if(!Double.isFinite(lon)||!Double.isFinite(lat)||Math.abs(lon)>180||Math.abs(lat)>90)throw new IllegalArgumentException();
            }catch(Exception e){throw new com.jzo2o.common.expcetions.ForbiddenOperationException("经纬度格式或范围无效");}
        }
    }


    @Override
    public List<AddressBookResDTO> getByUserIdAndCity(Long userId, String city) {

        List<AddressBook> addressBooks = lambdaQuery()
                .eq(AddressBook::getUserId, userId)
                .eq(AddressBook::getIsDeleted,0).eq(AddressBook::getCity, city)
                .list();
        if(CollUtils.isEmpty(addressBooks)) {
            return new ArrayList<>();
        }
        return BeanUtils.copyToList(addressBooks, AddressBookResDTO.class);
    }

    @Override
    public AddressBookResDTO findDefaultAddress() {
        //用户id  默认地址
        //select * from address_book where user_id = 登录用户 and is_default = 1
        AddressBook addressBook = this.lambdaQuery()
                .eq(AddressBook::getUserId, UserContext.currentUserId())//登录用户id
                .eq(AddressBook::getIsDeleted,0).eq(AddressBook::getIsDefault, 1)//默认地址
                .one();
        if (ObjectUtil.isNull(addressBook)){
            return null;
        }

        //转换
        return BeanUtil.copyProperties(addressBook,AddressBookResDTO.class);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void add(AddressBookUpsertReqDTO addressBookUpsertReqDTO) {
        lockUser();validateLocation(addressBookUpsertReqDTO);
        //当前用户id
        Long userId = UserContext.currentUserId();

        //1. 如果新增地址设为默认，则将当前用户的其它地址设置为非默认
        if (1 == addressBookUpsertReqDTO.getIsDefault()) {
            //update address_book set is_default = 0 where user_id = 当前用户
            this.lambdaUpdate().set(AddressBook::getIsDefault, 0)
                    .eq(AddressBook::getUserId, userId)
                    .update();
        }

        //2. 拷贝赋值
        AddressBook addressBook = BeanUtil.toBean(addressBookUpsertReqDTO, AddressBook.class);
        addressBook.setUserId(userId);

        //3. 如果请求体中没有经纬度，则调用第三方api根据详细地址获取经纬度
        if (ObjectUtil.isEmpty(addressBookUpsertReqDTO.getLocation())) {
            //组装详细地址
            String completeAddress = addressBookUpsertReqDTO.getProvince() +
                    addressBookUpsertReqDTO.getCity() +
                    addressBookUpsertReqDTO.getCounty() +
                    addressBookUpsertReqDTO.getAddress();
            //远程请求高德获取经纬度
            LocationResDTO locationDto = mapApi.getLocationByAddress(completeAddress);
            //经纬度(字符串格式：经度,纬度),经度在前，纬度在后
            if(locationDto==null||StringUtils.isEmpty(locationDto.getLocation()))throw new com.jzo2o.common.expcetions.ForbiddenOperationException("无法定位该地址，请补充详细地址");
            String location = locationDto.getLocation();
            addressBookUpsertReqDTO.setLocation(location);
        }

        validateLocation(addressBookUpsertReqDTO);
        if (StringUtils.isNotEmpty(addressBookUpsertReqDTO.getLocation())) {
            // 经度
            addressBook.setLon(NumberUtils.parseDouble(addressBookUpsertReqDTO.getLocation().split(",")[0]));
            // 纬度
            addressBook.setLat(NumberUtils.parseDouble(addressBookUpsertReqDTO.getLocation().split(",")[1]));
        }

        //4. 执行保存操作
        getBaseMapper().insert(addressBook);
    }

    @Override
    public PageResult<AddressBookResDTO> page(AddressBookPageQueryReqDTO addressBookPageQueryReqDTO) {
        //设置分页参数
        Page<AddressBook> page = PageUtils.parsePageQuery(addressBookPageQueryReqDTO, AddressBook.class);

        //设置查询条件
        LambdaQueryWrapper<AddressBook> wrapper =
                Wrappers.<AddressBook>lambdaQuery().eq(AddressBook::getIsDeleted,0).eq(AddressBook::getUserId, UserContext.currentUserId());

        //分页查询
        Page<AddressBook> addressBookPage = baseMapper.selectPage(page, wrapper);

        return PageUtils.toPage(addressBookPage, AddressBookResDTO.class);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void updateAddressBook(Long id, AddressBookUpsertReqDTO addressBookUpsertReqDTO) {
        lockUser();own(id);validateLocation(addressBookUpsertReqDTO);
        //1. 如果修改地址设为默认，则将当前用户的其它地址设置为非默认
        if (1 == addressBookUpsertReqDTO.getIsDefault()) {
            this.lambdaUpdate().set(AddressBook::getIsDefault, 0)
                    .eq(AddressBook::getUserId, UserContext.currentUserId())
                    .update();
        }

        //2. 拷贝赋值
        AddressBook addressBook = BeanUtil.toBean(addressBookUpsertReqDTO, AddressBook.class);
        addressBook.setId(id);

        //3. 如果请求体中没有经纬度，则调用第三方api根据详细地址获取经纬度
        if (ObjectUtil.isEmpty(addressBookUpsertReqDTO.getLocation())) {
            //组装详细地址
            String completeAddress = addressBookUpsertReqDTO.getProvince() +
                    addressBookUpsertReqDTO.getCity() +
                    addressBookUpsertReqDTO.getCounty() +
                    addressBookUpsertReqDTO.getAddress();
            //远程请求高德获取经纬度
            LocationResDTO locationDto = mapApi.getLocationByAddress(completeAddress);
            //经纬度(字符串格式：经度,纬度),经度在前，纬度在后
            if(locationDto==null||StringUtils.isEmpty(locationDto.getLocation()))throw new com.jzo2o.common.expcetions.ForbiddenOperationException("无法定位该地址，请补充详细地址");
            String location = locationDto.getLocation();
            addressBookUpsertReqDTO.setLocation(location);
        }

        validateLocation(addressBookUpsertReqDTO);
        if (StringUtils.isNotEmpty(addressBookUpsertReqDTO.getLocation())) {
            // 经度
            addressBook.setLon(NumberUtils.parseDouble(addressBookUpsertReqDTO.getLocation().split(",")[0]));
            // 纬度
            addressBook.setLat(NumberUtils.parseDouble(addressBookUpsertReqDTO.getLocation().split(",")[1]));
        }

        //4. 执行修改
        baseMapper.updateById(addressBook);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void updateDefaultStatus(Long id, Integer flag) {
        lockUser();own(id);
        if(flag==null||(flag!=0&&flag!=1))throw new com.jzo2o.common.expcetions.ForbiddenOperationException("默认地址标记须为0或1");
        //1. 如果设默认地址，先把其他地址取消默认
        if (1 == flag) {
            this.lambdaUpdate().set(AddressBook::getIsDefault, 0)
                    .eq(AddressBook::getUserId, UserContext.currentUserId())
                    .update();
        }

        //2. 修改
        AddressBook addressBook = new AddressBook();
        addressBook.setId(id);
        addressBook.setIsDefault(flag);
        getBaseMapper().updateById(addressBook);
    }
}
