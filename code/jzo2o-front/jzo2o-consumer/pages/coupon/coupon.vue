<!--我的优惠券列表-->
<template>
  <view class="coupon-page">
    <NavBar
      title="我的优惠券"
      :isShowBack="true"
      :handleToLink="handleToLink"
    ></NavBar>
    <scroll-view class="scroll-view-content" scroll-y :scroll-top="scrollTop" @scroll="onScroll" @scrolltolower="onReachBottom" :lower-threshold="80">
      <view class="pageCon appList itemListBox orderBox">
        <view v-if="netStatus">
          <List
            :itemData="itemData"
            :activeTab="params.status"
            @setTabIndex="setTabIndex"
            :moreStatus="moreStatus"
            :couponTabData="couponListTabData"
            :loading="loading"
            :type="type"
            @handleDelete="handleDelete"
            @onReachBottom="onReachBottom"
          ></List>
        </view>
        <!-- 断网显示的页面 -->
        <net-fail v-else :handleToRefresh="handleToRefresh"></net-fail>
      </view>
    </scroll-view>
  </view>
</template>

<script setup>
import { ref, reactive, nextTick } from 'vue';
import { onShow, onLoad } from '@dcloudio/uni-app';
import { useStore } from 'vuex';
// 接口
import { getMyCouponList } from '@/pages/api/coupon.js';
import { couponListTabData } from '@/utils/commonData.js';
// 组件
// 列表
import List from './components/list.vue';
// ------定义变量------
const store = useStore(); //存储获取数据
const users = store.state.user; //获取存储数据
const typeVal = ref(users.backLink);
const type = ref(2);
const deleteRef = ref(null); //定义取消弹层ref
const itemData = ref([]); //预约数据
const moreStatus = ref('more'); //加载更多状态 loading  more noMore
const netStatus = ref(true); // 是否断网
const loading = ref(false); // 是否展示加载更多
const orderId = ref(); //预约id

const params = reactive({
  status: 1,
  lastId:'',
});
const pages = ref(0); // 单页条数
const isSendRequest = ref(false); // 是否继续发送请求
const isback = ref(false); //是否触发了左上角返回按钮
const requestVersion = ref(0);
const scrollTop = ref(0);
let lastScrollTop = 0;
let inFlight = false;
// ------定义方法------
onLoad((options) => {
  if (options.str) {
    typeVal.value = options.str;
    store.commit('user/setOrderType', false);
  }
  typeVal.value = users.backLink;
  store.commit('user/setOrderType', false);
});

const getNewData = async () => {
  if (inFlight || isSendRequest.value) return;
  const version = requestVersion.value;
  const query = { ...params };
  inFlight = true;
  moreStatus.value = 'loading';
  loading.value = false;
  await getMyCouponList(query)
    .then((res) => {
      if (version !== requestVersion.value) return;
      if (res.data.code == 200) {
        const { data } = res.data;
        const items = Array.isArray(data) ? data : [];
        const existing = new Map(itemData.value.map(item => [String(item.id), item]));
        items.forEach(item => existing.set(String(item.id), item));
        itemData.value = [...existing.values()];
        pages.value = items.length;
        isSendRequest.value = items.length < 10;
        moreStatus.value = isSendRequest.value ? 'noMore' : 'more';
        if (items.length) params.lastId = items[items.length - 1].id;
        netStatus.value = true;
      } else throw new Error(res.data.msg || '优惠券列表加载失败');
    })
    .catch((err) => {
      if (version !== requestVersion.value) return;
      uni.showToast({
        title: err.message || '优惠券列表加载失败，请重试',
        duration: 1000,
        icon: 'none',
      });
      netStatus.value = false;
    })
    .finally(() => {
      if (version !== requestVersion.value) return;
      inFlight = false;
      loading.value = true;
      uni.stopPullDownRefresh();
    });
};
const onScroll = (event) => {
  lastScrollTop = event.detail.scrollTop;
};
const resetList = () => {
  requestVersion.value += 1;
  inFlight = false;
  isSendRequest.value = false;
  itemData.value = [];
  pages.value = 0;
  params.lastId = '';
  // Keep the cached scroll-view mounted; remounting in onShow breaks its H5 activated hook.
  scrollTop.value = lastScrollTop;
  nextTick(() => {
    scrollTop.value = 0;
  });
  getNewData();
};
onShow(resetList);

// tab触发切换
const setTabIndex = (index) => {
  params.status = index;
  resetList();
};
// 上拉更多数据
const onReachBottom = () => {
  getNewData();
};
//删除
const handleDelete = (id) => {
  orderId.value = id;
  deleteRef.value.popup.open();
};
// 列表页返回
const handleToLink = () => {
  // 返回的时候需要把订单列表页的当前状态设置为0
  store.commit('user/setOrderStatus', '');
  // 如果是从首页进来的绑定页面，返回到首页，否则返回到绑定列表页
  isback.value = true; //是否触发了左上角返回按钮
  if (typeVal.value === 'my' || typeVal.value === 'pay') {
    store.commit('setFootStatus', 3);
    uni.redirectTo({
      url: '/pages/my/index',
    });
  } else {
    store.commit('setFootStatus', 0);
    uni.reLaunch({
      url: `/pages/index/index`,
    });
    // }
  }
};
const handleToRefresh = () => {
  resetList();
};
</script>
<style src="./index.scss" lang="scss" scoped></style>
<style lang="scss" scoped>
.coupon-page {
  height: 100vh;
  :deep(.NavBar) {
    background: #fff !important;
    position: fixed;
    top: 0;
    width: 100%;
    z-index: 999;
  }
}
.scroll-view-content {
  height: 100vh;
  box-sizing: border-box;
  padding-top: 259rpx;
  :deep(.itemTab .tabBox) {
    box-sizing: border-box;
    background: #fff !important;
    position: fixed;
    top: 166rpx;
    width: 100%;
    z-index: 999;
    font-size: 28rpx;
    justify-content: space-evenly;
  }
}
</style>
