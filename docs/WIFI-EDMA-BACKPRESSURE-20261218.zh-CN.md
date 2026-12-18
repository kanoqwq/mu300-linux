# SC2355 PCIe CH10 反压与直接提交失败恢复

## 来源及边界

用户提供 F50 报告，运行 7.2.8，满负载下 CH10 拒绝提交计数持续增长，
同时存在 `push link fail: -11`。从本地 2026-12-15 的正式 ZIP 流式读取
`lib/modules/7.2.8/` 两个文件，确认大小和 SHA-256 与报告完全匹配：

- wcn_bsp.ko：942256 字节，`4ffb9600f5785700c25e80acf6564038598aabc2198e9dd45639dcae8efb7c83`。
- sprd_wlan_combo.ko：1090368 字节，`c8dab065143bfea5dafb1016826b07c3f22d0f084209ae5c16c8a7ec44b3d637`。

这些摘要仅用于追溯交付件，不是运行时支持条件。

对照 [上游 PR #359](https://github.com/dikeckaan/mu300-linux/pull/359)
最终合入的 `9b34688048ecb2fc7e86f3aeafa889022a7b66b4`，本分支已有自己的
EAGAIN 重试、拒绝时不转移所有权、DMA 完成唤醒和累计计数，但漏了该 PR 的
错误日志分类、每分钟限频及直接提交失败后的空队列状态恢复。

CH10 同时承载 TX 地址及 RX 地址补充。队列暂满返回 -EAGAIN，累计拒绝数包含
重复尝试，不能解释为丢包数。上游不再打印 -EAGAIN 错误，日志归零不代表
真实反压归零。报告没有 panic，不足以证明所有长期内存风险均不存在；反之，
这份报告也没有证明每分钟约 130 次暂满来自 DMA 永久卡死或缓冲泄漏。

## 最小修正

- `edma_push_link_async()` 直接提交失败后，在已有队列锁内检查 pending 数量；
  仅当没有排队项时清除 status，使后续请求能重新直接提交。
- 期间已经接收的排队项继续保留：失败路径不弹出、不释放、不重新提交它们。
  不处理上游 PR 明确排除的“已有已接收项但永远没有完成事件”的扩展问题。
- `edma_pending_q_buffer()` 暂满提示改为 INFO，每 60 秒最多一条，保留累计值。
- WLAN 的 `tx_push_failures` 仍记录每次非零返回，包括 -EAGAIN；仅非 EAGAIN
  返回继续打印原有限频错误。sysfs 路径、字段名及统计含义均不改变。
- 不改变队列深度、聚合、credit、发送返回码或现有完成事件唤醒；不添加轮询、
  调制解调器重启或周期性重启 Wi-Fi。

6.18／7.2 直接共用 `upstream/modules`。5.4 在既有 KPATCHES 顺序中加入
`sprdwcn-zz-edma-backpressure.patch`，WLAN 则由原有 `wlan_combo-*.patch`
通配链带入 `wlan_combo-zz-edma-backpressure.patch`。E5 的 SDIO、Pro 的
AIC8800 不应用这项 PCIe 补丁。

现有打包路径会检查无线源码相对模块的变化；修复需要交付与各自内核匹配的
WCN/WLAN 模块。完整包、普通更新和差分沿用原来的驱动文件交付，不改安装器。

## 离线回归

`test_wifi_edma_backpressure.py` 从实际生产 C 源码提取函数，以 ASan／UBSan
执行，不另写一套队列算法作为被测代码：

1. 直接提交失败且队列为空，忙标记清除，下一次提交可以成功。
2. 注入另一个生产者在直接提交期间成功入队：失败处理保留队列和忙标记，
   完成处理后仍按原顺序发送一次。
3. 12,000 次满队列重试不改变队列或所有权，累计值精确增长；模拟 120 秒内
   仅两条 INFO，没有 WARN。
4. 10,000 次立即完成，不覆盖完成处理已经清除的忙标记。
5. 10,000 轮交错失败、三项已接收队列及环绕，保持 FIFO，共 40,000 次底层提交。
6. RX 直接路径的返回码和队列状态不变；WLAN 40,000 次成功／暂满／硬错误组合，
   保留 30,000 次失败提交计数，只为 20,000 次硬错误打印错误。

旧代码负对照的 7 项中 3 项按预期失败，分别对应空队列恢复、日志级别／频率、
EAGAIN 错误分类。修正后 7 项全部通过。该交错测试使用可控注入点，不等同于
真实无线硬件上的并发压力验收。

另外，`wifi_edma_legacy.py` 只读现有原厂源码缓存的两个文件，严格沿现有
构建器的补丁顺序和 GNU patch 参数应用。两文件各自涉及的全部补丁应用后，
同一 7 项生产 C 回归全部通过，没有复制或修改完整原厂源码缓存。

原有 `test_wifi*.py` 扩散回归：66 项中 61 项通过，5 项因未提供其要求的
MU300_WRT_IMAGE／MU300_WIFI_TEST_IMAGE 而跳过；不能将跳过项算作通过。

日志：

- 旧代码负对照：`out/build-logs/20261217-205605-edma-before-control-736706/command.log`。
- 修正后 C 回归：`out/build-logs/20261217-205702-edma-fixed-native-736746/command.log`。
- 原有无线回归：`out/build-logs/20261217-205804-edma-wifi-regression-736783/command.log`。
- 原厂有序补丁链：`out/build-logs/20261217-205953-edma-legacy-patch-chain-743410/command.log`。

本轮未连接或部署实机，不将离线回归称作用户满负载故障的硬件验收。

## 配套模块构建

通过登记的 `mu300-mainline-clean-tf-7-2` 缓存和
`upstream/build-modules.sh wcn_bsp sprd_wlan_combo`，分别对 7.2.8、6.18.54
编译 WCN/WLAN。两组均成功，分别保留匹配的内核 Image／配置及模块集合；
未修改内核配置或重编安装器。构建仍有厂商源码已有的警告，不声称零警告。

- 7.2.8：`out/build-logs/20261217-210024-edma-modules-72-743485/command.log`。
- 6.18.54：`out/build-logs/20261217-210231-edma-modules-618-743512/command.log`。
- 最终清单验证：`out/build-logs/20261217-210351-edma-artifacts-verified-743538/command.log`。

两组 `modules.sha256` 的 Image、kernel.config 和全部模块均校验通过；
两个新驱动的 vermagic 分别匹配各自内核，计数接口及新反压日志字符串存在。
实际交付缓存保持 `kernels/mu300-7.2.8` 和 `kernels/mu300-6.18.54`，没有跨线混用。
本轮尚未重新生成完整 ZIP 或刷入设备。
