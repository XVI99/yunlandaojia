<!--选择取消原因-->
<template>
  <view class="pageCon cancelBox">
    <!-- 标题 -->
    <NavBar
      :title="title"
      :isShowBack="true"
      :handleToLink="handleToLink"
    ></NavBar>
    <!-- end -->
    <view :style="{ paddingTop: capsuleBottom + 'px' }">
      <view class="radioList">
        <radio-group @change="radioChange">
          <label
            class="uni-list-cell uni-list-cell-pd"
            v-for="(item, index) in cancelCauseData"
            :key="index"
          >
            <view>{{ item.label }}</view>
            <view>
              <radio color="#F74346" :value="item.label" />
            </view>
          </label>
        </radio-group>
      </view>
      <view class="pageFoot">
        <button
          :disabled="!canSubmit || isSendRequest"
          :class="canSubmit ? 'agree-btn btn' : 'disabled-btn btn'"
          @click="handleSubmit()"
        >
          提交
        </button>
      </view>
    </view>
  </view>
</template>

<script setup>
import { ref, computed } from 'vue';
import { onLoad } from '@dcloudio/uni-app';
// 基本数据
import { cancelCauseData } from '@/utils/commonData.js';
import { tostTip } from '@/utils/index.js';
// 接口
import { cancelOrder } from '@/pages/api/order.js';
import { useStore } from 'vuex';
// 组件
// ------定义变量------
const store = useStore(); //存储获取数据
const isSendRequest = ref(false); // 是否继续发送请求
const cancelData = ref(''); //要取消的内容
const orderId = ref(null); //订单id
const type = ref(null); //用来区分是取消还是退款
const title = ref(''); //标题
const tradingOrderNo = ref(''); //交易号
//胶囊底部距离头部的距离
let capsuleBottom = ref();
// ------定义方法------
onLoad((option) => {
  uni.getSystemInfo({
    success: (res) => {
      capsuleBottom.value = (typeof uni.getMenuButtonBoundingClientRect === 'function' ? uni.getMenuButtonBoundingClientRect().bottom : 40) + 4;
    },
  });
  orderId.value = option.id;
  tradingOrderNo.value = option.tradingOrderNo;
  type.value = option.type;
  // 判断是取消还是退款
  if (type.value === '4') {
    title.value = '取消原因';
  } else {
    title.value = '退款原因';
  }
});

const canSubmit = computed(() => {
  if (cancelData.value) {
    return true;
  } else {
    return false;
  }
});
// 触发选择事件
const radioChange = (e) => {
  cancelData.value = e.detail.value;
};
// 确定操作
const handleSubmit = async () => {
  if (!canSubmit.value || isSendRequest.value) return;
  isSendRequest.value = true;
  try {
    const res = await cancelOrder({
      id: orderId.value,
      cancelReason: cancelData.value,
    });
    if (res.data.code !== 200) {
      tostTip(res.data.msg || '提交失败，请重试');
      return;
    }
    tostTip('取消申请已处理');
    setTimeout(() => uni.navigateBack({ delta: 1 }), 800);
  } catch (error) {
    tostTip(error?.data?.msg || '网络异常，请重试');
  } finally {
    isSendRequest.value = false;
  }
};
// 列表页返回订单列表
const handleToLink = () => {
  uni.navigateBack({
    delta: 1,
  });
};
</script>

<style src="./index.scss" lang="scss" scoped></style>
<style lang="scss" scoped>
:deep(.NavBar) {
  background: #fff !important;
  position: fixed !important;
  top: 0;
  width: 100%;
  z-index: 999;
}
</style>
