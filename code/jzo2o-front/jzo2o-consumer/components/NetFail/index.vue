<!-- 断网组件 -->
<template>
	<view class="net-fail">
		<view aria-label="网络不可用" style="font-size:64rpx;color:#999;text-align:center">⚠</view>
		<p class="tips">请检查网络</p>
		<div class="btn" @click="handleTo">重新加载</div>
	</view>
</template>

<script setup>
	// 获取父组件值、方法
	const props = defineProps({
		handleToRefresh: { //用于自定义跳转
			type: Function
		}
	})
	//重新加载
	const handleTo = () => {
		props.handleToRefresh()
	}
</script>

<style src="./index.scss" lang="scss" scoped></style>
