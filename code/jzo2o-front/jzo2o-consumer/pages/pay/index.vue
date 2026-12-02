<!--支付订单-->
<template>
  <view class="pageCon appBox verifyBox">
    <!-- 标题 -->
    <NavBar
      title="支付订单"
      :isShowBack="true"
      :handleToLink="handleToLink"
    ></NavBar>
    <!-- end -->
    <view class="main" v-if="netStatus">
      <view class="headBox">
        <view class="time"
          >支付剩余时间<text>{{ times }}</text></view
        >
        <view class="tag">
          <view>订单总价</view>
          <view>{{ price }}元</view>
        </view>
        <view class="tag" v-if="cheapPrice !== 0">
          <view>优惠金额</view>
          <view class="cheap">-{{ cheapPrice == 0 ? 0 : cheapPrice.toFixed(2) }}元</view>
        </view>
        <view class="tag">
          <view>待付金额</view>
          <view
            ><text class="cheap">{{ (price - cheapPrice).toFixed(2) }}元</text
            ></view
          >
        </view>
      </view>
      <view class="payBox">
        <view class="wxImg">
          <image class="" src="../../static/wechat.png" />
          微信支付
        </view>
        <view class="check">
          <!-- 选择框 -->
          <uni-data-checkbox
            multiple
            :localdata="range"
            v-model="radio1"
            @change="payChange(1)"
          ></uni-data-checkbox>
        </view>
      </view>
      <view class="payBox">
        <view class="wxImg">
          <image class="" src="../../static/zfb@2x.png" />
          支付宝支付
        </view>
        <view class="check">
          <!-- 选择框 -->
          <uni-data-checkbox
            multiple
            :localdata="range"
            v-model="radio2"
            @change="payChange(2)"
          ></uni-data-checkbox>
        </view>
      </view>
      <view class="pageFoot">
        <view>
          还需支付：<text>{{ (price - cheapPrice).toFixed(2)  }}元</text>
        </view>
        <button @click="getTradeImg" class="agree-btn btn" :disabled="busy || !orderLoaded" :loading="busy">{{ busy ? '处理中' : '确认支付' }}</button>
      </view>
    </view>
    <uni-popup
      ref="popup"
      :is-mask-click="true"
      mask-background-color="rgba(0,0,0,0.6)"
    >
      <view class="img">
        <image :src="qrCodeImg" mode="scaleToFill" />
      </view>
      <button class="agree-btn btn paySuccess" @click="handleClickPayResult">支付完成</button>
    </uni-popup>
  </view>
</template>

<script setup>
import { ref } from 'vue';
import { onLoad, onShow, onHide, onUnload } from '@dcloudio/uni-app';
import { useStore } from 'vuex';
// 基本数据
// 接口
import { payOrder, getOrderPayResult, getOrderDetail } from '@/pages/api/order.js';
import {
  formatDuringToTime,
} from '@/utils/index.js';
// ------定义变量------
const store = useStore(); //存储获取数据
const users = store.state.user; //获取存储数据
const rocallTime = ref(''); //倒计时
const times = ref(null);
const netStatus = ref(true); //判断有无网
const radio1 = ref([1]);
const radio2 = ref([0]);
const popup = ref(null);
let capsuleBottom = ref();
const price = ref(0);
const id = ref('');
const qrCodeImg = ref('');
const isback = ref(false); //是否触发了左上角返回按钮
const tradingChannel = ref('WECHAT_PAY');
const historyChanel = ref(''); // 记录上一次的支付方式
const payNum = ref(0); // 请求次数
const orderLoaded = ref(false);
const busy = ref(false);
const cheapPrice = ref(0)
const range = ref([
  {
    text: '',
    value: 1,
  },
]);
// ------定义方法------
//胶囊底部距离头部的距离
onLoad((option) => {
  clearInterval(rocallTime.value);
  id.value = option.id;
  // getTradeStatusTime();
  uni.getSystemInfo({
    success: (res) => {
      capsuleBottom.value = (typeof uni.getMenuButtonBoundingClientRect === 'function' ? uni.getMenuButtonBoundingClientRect().bottom : 40) + 10;
    },
  });
  // formData.value = JSON.parse(decodeURIComponent(option.item));
});

// 同一次支付请求尚未完成时禁用按钮，后端仍负责幂等和状态校验。
const getTradeImg = async () => {
  if (!orderLoaded.value || busy.value) return;
  busy.value = true;
  try {
    const response = await payOrder({ tradingChannel: tradingChannel.value }, id.value);
    const result = response.data;
    if (result.code !== 200) throw new Error(result.msg || '创建支付失败');
    const payment = result.data;
    if (!payment.qrCode) throw new Error('支付二维码尚未就绪，请重试');
    qrCodeImg.value = payment.qrCode;
    popup.value.open();
  } catch (error) {
    uni.showToast({ title: error.message || '支付请求失败，请重试', icon: 'none' });
  } finally {
    busy.value = false;
  }
};

const handleClickPayResult = async () => {
  const response = await getOrderPayResult(id.value);
  const result = response.data;
  if (result.code !== 200) throw new Error(result.msg || '查询支付结果失败');
  if (result.data.payStatus === 4) {
    clearInterval(rocallTime.value);
    popup.value?.close();
    uni.showToast({ title: '支付成功', icon: 'none' });
    setTimeout(handleClickPay, 800);
  } else if ([3, 5].includes(result.data.tradingState)) {
    uni.showToast({ title: '交易已关闭，请重新下单', icon: 'none' });
    setTimeout(handleToOrder, 1000);
  } else {
    uni.showToast({ title: '尚未支付，请完成付款后查询', icon: 'none' });
  }
};

// ------定义方法------
onShow(async () => {
  clearInterval(rocallTime.value);
  orderLoaded.value = false;
  try {
    const response = await getOrderDetail(id.value);
    if (response.data.code !== 200) throw new Error('订单读取失败');
    const order = response.data.data;
    // 金额和下单时间以服务端订单为准，避免 URL 数值或时区丢失影响展示。
    price.value = Number(order.totalAmount);
    cheapPrice.value = Number(order.discountAmount || 0);
    if (order.payStatus === 4) { handleClickPay(); return; }
    if (order.ordersStatus !== 0) { handleToOrder(); return; }
    orderLoaded.value = true;
    runTimeBack(order.createTime, Number(order.paymentRemainingSeconds));
  } catch (error) {
    uni.showToast({ title: '订单读取失败，请返回重试', icon: 'none' });
  }
});
onHide(() => clearInterval(rocallTime.value));
onUnload(() => clearInterval(rocallTime.value));
// 订单倒计时
const runTimeBack = (val, serverRemaining) => {
  clearInterval(rocallTime.value);
  const end = Date.parse(val.replace(' ', 'T') + '+08:00');
  if (!Number.isFinite(end)) { times.value = '--:--'; return; }
  const m15 = 15 * 60 * 1000;
  // Use a server-calculated duration so VM/browser clock differences do not extend payment.
  const expires = Number.isFinite(serverRemaining)
    ? Date.now() + Math.max(0, Math.min(900, serverRemaining)) * 1000
    : end + m15;
  const update = () => {
    const remaining = Math.max(0, expires - Date.now());
    times.value = formatDuringToTime(remaining);
    if (remaining === 0) {
      clearInterval(rocallTime.value);
      handleToOrder();
    }
  };
  rocallTime.value = setInterval(update, 1000);
  update();
};
const payChange = (val) => {
  if (val === 1) {
    if (radio1.value.length > 0) {
      radio2.value = [];
      tradingChannel.value = 'WECHAT_PAY';
    }
  } else {
    if (radio2.value.length > 0) {
      radio1.value = [];
      tradingChannel.value = 'ALI_PAY';
    }
  }
};
// 跳转到订单列表页
const handleToOrder = () => {
  clearInterval(rocallTime.value);
  store.commit('user/setOrderStatus', '');
  store.commit('user/setBackLike', 'pay');
  uni.navigateTo({
    url: '/subPages/order/index',
  });
};
// 列表页返回列表
const handleToLink = () => {
  clearInterval(rocallTime.value);
  isback.value = true; //是否触发了左上角返回按钮
  store.commit('user/setBackLike', 'back');
  uni.navigateBack({
    delta: 1,
  });
};
// 下单成功后跳转到下单成功页面
const handleClickPay = () => {
  uni.redirectTo({
    url: '/pages/pay/components/paySuccessful',
  });
};
</script>
<style src="./index.scss" lang="scss" scoped></style>
<style lang="scss" scoped>
.img {
  width: 498rpx;
  height: 498rpx;
  border-radius: 24rpx;
  background-color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  image {
    width: 460rpx;
    height: 460rpx;
  }
}
.paySuccess{
  margin-top: 40rpx;
}
.cheap{
  color: #F74145;
}
</style>
