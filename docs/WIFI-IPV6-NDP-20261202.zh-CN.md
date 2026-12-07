# MU300 Wi-Fi IPv6 单播被 DHCPv4 状态误拦截

## 证据与结论

2026-12-02 用户报告：MU300、SC2355 PCIe、Linux 7.2.8 #117、OpenWrt
25.12.5，Wi-Fi 固件 fw_ver=59898。某客户端 IPv4 正常、能收到组播 RA，
但不能收到 AP 返回的单播 NA 或 IPv6 echo；切换随机 MAC 后暂时恢复。
报告包含 AP 抓包、客户端计数和 `ipv6 ethhdr->h_proto=dd86` 日志。
此处不保存报告中的个人 MAC、SSID 或公网地址。

`sc2355/tx.c:sprd_tx_filter_packet()` 的该日志紧接在
`dev_kfree_skb()` 之前：AP/GO 中，目标 LUT 不等于 4 且
`peer_entry[lut].ip_acquired == 0` 就直接丢弃 IPv6。`dd86` 是小端主机
直接打印网络字节序 EtherType 的结果，并非 EtherType 损坏。

`ip_acquired` 在关联生命周期中清零，IPv4 DHCP REQUEST/ACK 路径和
IPv4 地址通知等路径会置位；它不能代表客户端的 IPv6 可用性。
因此这个条件会阻止 IPv6 自身建立邻居关系，亦会阻止后续 IPv6 数据。
AP 组播通常走 LUT 4，可绕过条件，解释了 RA 正常而单播 NA 失败的组合。
GO 组播默认 LUT 5，还会受到同一条件影响。

**已确认**：报告日志对应驱动主动丢包；原函数可在离线测试中复现
“关联 peer 的 IPv4 标记为 0 时 NA 被释放”。代码追溯到现有驱动导入提交
`b826b1950`，并非本次调查新引入。

**尚未确认**：故障机为何始终未将该特定 MAC 的标记置位。DHCP 状态、
租约复用等只是假设，换 MAC 本身不能证明存在 MAC 黑名单。
报告中的 API 版本差异及周期性 change_beacon 日志也不足以证明是根因。
AP 的 outgoing 抓包只说明报文进入发送路径，不证明已发到空口。

## 修改范围

移除上述 IPv6 对 `ip_acquired` 的依赖和多余局部变量。保留 DHCP
记账、BA 建立条件、ARP/DNS/DHCPv6/VoWiFi/EAPOL 路径、PCIe 数据队列、
SDIO 原组播处理，以及底层对未关联单播 peer 的拒绝检查。
保留目的 MAC 的已有写入，后续 VoWiFi LUT 查询仍依赖它。

修改位于两款在用内核共用的 tracked vendor module 源码；6.18/7.2
后续需通过原构建路径重新编译 `sprd_wlan_combo.ko` 后交付。未更改
odhcpd relay、防火墙、NDP 服务、固件二进制或 API 版本。

## 离线验证

测试直接提取当前 C 函数，用宿主编译器和 ASan/UBSan 执行，硬件接口为
测试替身；这不是空口或实际固件验证。

- 修改生产代码前，新增单播 NA 用例进入 `dev_kfree_skb()`，测试失败。
- 修改后该用例通过；192 组 IPv6 矩阵覆盖标记 0/1、PCIe/SDIO、
  AP/GO/STA、单播/组播、TCP/UDP/扩展头及 RS/RA/NS/NA/echo reply。
- DHCPv6 在标记 0/1、单播/组播时保留命令路径；VoWiFi、EAPOL 保留。
- IPv4 DHCP REQUEST/ACK 仍更新标记；ARP 和 AP/GO DNS 路径保持原行为。
- 相关 skb 所有权、重试、回压、TX 完成回收、RX 转发和 diff 配置保留回归
  共 19 项通过；原有未关联单播拒绝测试同时覆盖 PCIe/SDIO。

复现命令（仓库根目录，Linux 宿主）：

```sh
PYTHONPATH=tests python3 -m unittest -v \
  test_wifi_multicast_queue test_wifi_tx_logging test_wifi_skb_headroom \
  test_wifi_tx_retry test_wifi_txc_reclaim test_wifi_rx_forward \
  test_wifi_diff_preserve
```

未刷机、未进行实机验收、未生成新发布包。实机需保持原故障 MAC，验证
网关邻居解析、NA 接收计数及 IPv6 双向连通，并对照其他客户端和 IPv4。

## Pro / E5 范围核对

同日核对另外两个仓库的实际构建输入，而非仅搜索遗留同名文件：

- U30 Pro / F50 Pro 的 profile、`native-wifi.config` 和原生 Makefile
  选择 AIC8800 SDIO。`rwnx_start_xmit()` / 目标站点选择路径没有
  `ip_acquired` 或“先有 IPv4 才允许 IPv6”的条件。DHCP 分支用于优先级
  处理，不是本次 SC2355 的 IPv6 丢弃门槛。Pro 仓库继承的旧 SC2355
  文件仍含旧条件，但不属于两款 Pro 的正式 Wi-Fi 驱动路径，未作修改。
- E5 的注册基线 `020b970e351eee3887e6caaf2d653926e7086e44`
  及九机型准备源码中的 `sprd_tx_filter_packet()` 均没有该条件。
  使用现有 `devices/common/test_wifi_tx.py` 的宿主 C 框架，分别读取
  E5、T551M、M8、T512N、远航41S、K1、LYM10K、Y60、畅行60 的
  注册源码/独立 source view；每款执行 48 个 RS/RA/NS/NA 用例
  （IPv4 标记 0/1 × AP/GO/STA × 单播/组播 × 四类 NDP），共 432 个
  用例通过，并执行原 IPv4/IPv6、DNS/DHCP/VoWiFi/EAPOL/RTSP 路由断言。
  编译执行开启 ASan/UBSan；临时宿主测试没有修改源码缓存。

本次缺陷不需要给 Pro / E5 增加补丁；该结论只针对已定位的 DHCPv4
标记误拦截，不代表已经验证两系列所有 IPv6 场景或固件内部行为。

## 追加副作用复核

用户要求再次验证后，将离线范围扩展为以下六组，共 39 项测试全部通过：

1. 新旧分类函数对照：历史函数固定在测试 fixture，当前函数直接从生产
   `tx.c` 提取。1,728 组覆盖 PCIe/SDIO、AP/GO/STA、标记 0/1、
   单播/组播、IPv4/IPv6/ARP/TDLS/PREAUTH/PAE、下游分类结果及 NPI
   选择；除原先丢弃 IPv6 的分支外，返回值、队列调用、peer 状态和
   debug 计数一致，报文字节不变。另做 200,000 次标记变化连续调用，
   不错误丢弃 IPv6、不替用户把标记强制置 1。这是状态模拟，不是实机重连。
2. 实际 IP/组播函数矩阵：192 组 IPv6 路由用例及 NA、IPv4 DHCP、
   ARP、DNS、DHCPv6、VoWiFi、EAPOL 检查再次通过。
3. TX 所有权、回压和重试：原 skb 保留、分配失败、命令前缀、队列额度、
   停发/完成交错及未关联单播拒绝均通过。
4. TX 完成回收、RX 转发/补充和扫描生命周期：无丢失完成通知、额外复制、
   DMA 错误复用或重复完成；验证的是现有驱动函数和测试故障注入。
5. 更新和配置保留：diff、已保存角色/认证方式、关闭热点、密码及未提交
   配置的既有行为通过，没有修改 UCI 默认或重置用户无线设置。
6. WCN 掉电/恢复：现有 pthread 竞态、BAR 生命周期、看门狗、退避、
   仅恢复目标无线接口和正常 remove 行为通过。

扩展验证命令：

```sh
PYTHONPATH=tests python3 -m unittest -v \
  test_wifi_ipv6_filter_compat test_wifi_multicast_queue \
  test_wifi_tx_logging test_wifi_skb_headroom test_wifi_tx_retry \
  test_wifi_txc_reclaim test_wifi_rx_forward test_wifi_rx_refill_resume \
  test_wifi_scan_lifecycle test_wifi_diff_preserve test_wifi_config_preserve \
  test_wifi_upstream_fixes test_wcn_power_race test_wcn_recovery
```

生产改动仍只有 `sprd_tx_filter_packet()` 的错误 IPv6 门槛；此次未增加
固件命令、定时任务、重置流程、全局 ready 标志或额外特性限制。
分类对照/包矩阵使用 ASan/UBSan；其他回归沿用各测试自身的编译选项。
结论是未发现离线可见的副作用，不将有限宿主测试视为固件内部行为、
空口收发、性能或真实掉电恢复的实机验收。未刷机或生成发布包。
