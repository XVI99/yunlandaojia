# 首页与热门服务缓存

`jzo2o-foundations` 的 `hotServeList(regionId)` 按区域缓存结果：

- 缓存名：`JZ_CACHE:HOT_SERVE`；按当前默认前缀生成的 Redis 键为 `JZ_CACHE:HOT_SERVE::区域编号`。
- 非空列表：使用 `cacheManagerForever`，不设置自动过期时间。
- 空列表：使用 `cacheManager30Minutes`，实际为 30 分钟加 0～99 秒；偏移在管理器初始化时生成，并非逐条写入随机。
- 区域禁用成功后，删除开通区域列表、本区域首页服务列表和热门服务列表缓存。
- 手动区域缓存刷新接口仍可清除对应缓存。

## 每日刷新任务

任务类：`SpringCacheSyncHandler`；JobHandler：`activeRegionCacheSync`。
任务先删除并回填开通区域列表，再逐个开通区域删除并回填首页服务列表、热门服务列表。
删除使用 Spring Cache API，与查询注解共享缓存名和键，不额外手工拼接 Redis 前缀。
查询通过注入的 Service 代理执行，确保命中缓存注解；区域列表的缓存注解已从 Controller 移至 Service。
失败直接向调度器抛出异常，本轮可能已刷新部分区域；再次执行会重新删除并回填。

在 XXL-JOB 调度中心配置：

| 配置 | 值 |
| --- | --- |
| 执行器 | 当前 foundations 服务注册的执行器 AppName |
| 运行模式 | BEAN |
| JobHandler | `activeRegionCacheSync` |
| 调度类型 | CRON |
| Cron | `0 0 0 * * ?` |
| 执行参数 | 留空 |
| 阻塞处理策略 | 单机串行 |
| 路由策略 | FIRST，选择一个执行器执行整轮刷新 |

每日零点以调度中心时区为准；如要求北京时间零点，请核对调度中心时区为 Asia/Shanghai。
需要启用 `xxl-job.enable`，并提供正确的调度中心地址与执行器配置。
本次仅提供代码与配置说明，未启动应用、Redis 或调度中心，也未创建、启用实际调度任务。
缓存变更按本章采用定时刷新策略，不承诺服务上架、价格修改、热门标记变更后立即更新列表。

## 无外部服务验证

在 `code` 目录执行：

```powershell
.\mvn-jdk11.cmd -o -s .mvn/settings.xml -f jzo2o-code/jzo2o-foundations/pom.xml -Pregion-cache-check test -B -ntp
```

测试只创建隔离的 Spring 缓存代理上下文，使用内存缓存和模拟 Mapper，不启动 Spring Boot、Nacos、Redis、MySQL 或 XXL-JOB 执行器。
