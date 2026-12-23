# 选定 PR 修复与验证（2026-12-23）

本轮由维护者明确选择 MU300 fork 的 PR #12、#13、#18、#19、#20、#22、#23、#24、#26，另允许在不改变当前正常路径的前提下纳入 #29。没有引入 #7 Linux 锁定、#25 内核升级、#27 conntrack 清理、#28 扫描改造或 #30 温控充电。

来源：https://github.com/kanoqwq/mu300-linux/pulls 。各补丁按实际生产调用路径适配，没有合并 PR 中其他历史修改，也没有更新共享安装器子模块。

## 修复范围

| 项目 | MU300 | Pro | E5 |
| --- | --- | --- | --- |
| #26：首次启动异常断电后 board.json 损坏 | preinit 先处理损坏元数据；首次默认配置明确启用 DHCPv4 | 同一初始化路径同步 | 独立 ucode preinit 处理；仅首次默认配置启用 DHCPv4 |
| #26：USB 固定租约与用户租约冲突 | 用户已有 IP/MAC 优先，不再添加冲突的自动租约 | 同步 | 仅首次设置 .2，已配置后整段退出，无同一升级时注入路径 |
| #22/#20：监控被 LED 返回值终止、重连原因丢失 | LED 附带操作不再结束监控；接入已有 stdout/stderr | 共享 mobile-data 修复；生产 mu300-post 是独立 Pro 实现，没有旧 cellwatch，不添加第二个监控 | 使用自己的 ModemManager 事件链，无此函数 |
| #23：热点实际成功却报失败 | 按 ubus 调用状态判断，不按空回复判断 | 已有正确处理，保留 | 使用命令返回状态，无同一判断 |
| #13：V50 卡源恢复失败中断 CP 启动 | 记录失败后继续启动 modem_control；保留现有 AT/RF 顺序 | 独立原生加载器，无此 V50 启动步骤 | 无此步骤 |
| #19：按键唤醒热点后又关闭 | 按键发 wake 前记录休眠，传递至原有派发器；双击保留第一次状态 | 在原生屏幕输入 owner 捕获状态，传至 panel-control/原有按键派发；保留电源长按和关机充电隔离 | 电源键只发送 wake，无同一 toggle 竞争，不引入额外动作 |
| #18：WFI 与深层空闲切换顺序 | 最深状态先关；网页调整前恢复 WFI | 继承页面对 UMS9632 不开放，原生服务没有调用该低延迟脚本，不套用 MU300 电源策略 | 同步当前受支持兼容节点的网页控制；不扩大机型支持范围 |
| #24：拓扑失败使 fw4 不生成规则 | 告警、暂不建 flowtable，其余规则仍加载；保留早期 RNDIS 管理 | 同步 | 同步 |
| #12：蓝牙请求者提前断开产生双重异常 | 仅忽略 drain/wait_closed 的 ConnectionError，其他异常仍上报 | 同步 | 不使用这份 asyncio 网关，无此异常链 |
| #29：UFS 回调兼容与初始化失败电源泄漏 | 同步当前 UFS 源码 | 不使用这份移植驱动 | 同步共用 UFS 源码 |

## 用户配置与交付边界

- 不重写用户已有 DHCP、APN、无线或 CPU 策略。已有被关闭的 DHCP 不按猜测自动开启；历史上已经存在的冲突租约也不盲删。
- MU300/Pro 已有 earlyusb 区域仅按需补入 rndis0，input/output 既有策略不改，forward 仍保持原值；重复运行无重复条目。
- 新 preinit 与辅助程序位于固件拥有的可更新路径，接入既有完整镜像 staging；添加相应存在性检查。Pro 屏幕仍走原生源码构建，更新本地适配摘要与原因，没有提供不配套的预编译模块。
- 新增 E5 固件逻辑使用 ucode，没有新增后台轮询或 Python 服务。MU300/Pro 的 Python 按键/蓝牙代码仅维护原实现，不增加新运行时依赖。
- 当前 6.18.54 与 7.2.8 的 UFS 回调仍选择原分支；正常初始化的电源/寄存器顺序不变，仅初始化失败后配平已开启的 vdd-mphy。API 回归另外覆盖 6.18.68、7.0.14、7.1.0。

## 离线回归记录

使用既有工作区和受控 build-release.py run 入口。目标 ucode/UCI 复用本机已有 OpenWrt 原生测试镜像，仅提取解释器及共享库，没有复制完整生产 rootfs。Docker 中使用既有 OpenWrt 25.12.5 目标镜像；没有连接设备。

1. MU300 蜂窝监控：28 项通过，执行真实 watch/led_up，覆盖 F50、V50、U30 Air、无 AT 回复、正常多轮运行和重连原因。
2. MU300 热点、按键、CPU 空闲与 UFS：41 项通过。覆盖真实 ucode、保留设置、并发锁、双击状态、失败回退、inotify 写入顺序，以及 C 回调/八个初始化失败点。
3. 首次启动配置：OpenWrt 自身 preinit、config_generate、15_odhcpd 断电遗留模拟，以及 board.json 保留/损坏备份。V50 整套切卡回归在最终轮重跑。
4. MU300 配置幂等、实际 loader 尾段、蓝牙断连和 fw4：11 + 11 项通过。热点 reload 的空成功回复与真正失败均覆盖。
5. Pro：45 项按键/热点/默认配置/蓝牙/原生屏幕 C 回归、11 项完整 fw4、7 项 board.json 回归通过。屏幕用真实 u30pro_ui.c 编译执行，覆盖休眠长按、函数/电源双击、第二次按键时记录已消失和关机充电隔离。
6. E5：4 项 preinit、5 项 CPU 空闲、2 项 UFS C 行为、11 项 fw4 回归通过。
7. 三仓库各自生产文件的首次引入、后续更新、中断回退与手动回退，通过真实差分生成器和应用器在临时根目录执行，保留 DHCP、无线、CPU 配置、联系人与额外插件。E5 使用合成小 ext4 镜像的实际 E5 发布解析路径，MU300/Pro 使用实际 tar-root 发布解析路径。Pro 559 项原生源码追溯检查通过。最终 V50 全矩阵及静态/普通更新迁移另记录于本轮日志。

中途发现并修正的是测试夹具问题：BusyBox standalone applet 绕过 PATH stub（/dev/full、chroot），以及 Docker Desktop 后旧 DrvFS cwd 失效；另更新了新增 RNDIS 单次迁移的旧断言。保留失败日志，最终矩阵重新执行，不把失败或跳过计为通过。

**验证边界：**以上均为离线源码/行为/交付验证，不是实机切卡、UFS 启动、无线吞吐或长期硬件验收。本轮未刷机、未编译完整内核、未打固件包、提交状态以 Git 历史为准。

## 最终收尾记录

- MU300 最终 V50 矩阵：33 项通过，包含执行真实 loader 尾段的失败注入，不只检查源文件。
- MU300 首次启动/掉电遗留矩阵独立复跑：7 项通过。
- 三仓库语法与 diff 检查通过：MU300 15 个 Python / 8 个 Shell / 4 个 ucode，Pro 12 / 5 / 2，E5 6 / 3 / 2。
- 普通完整镜像更新的 keep_config 真实函数测试通过，联系人、无线、凭据、插件、铃声、蓝牙配置和 APN 保留。
- 本地日志统一保存在 E5 仓库 `out/build-logs/` 的 `selected-pr-*` 任务中；MU300 前几轮位于其自己的 `out/build-logs/`。最终通过任务标签：`selected-pr-round1`、`selected-pr-round2-final`、`selected-pr-round4-final`、`selected-pr-round5`、`selected-pr-round6`、`selected-pr-round7-delivery`、`selected-pr-final-static`、`selected-pr-board-final`。
- 最终静态检查使用原生 Windows Git 读取 Windows 绝对路径 worktree，不改 `.git` 记录；原生测试镜像缺少的 socket 模块仅补入 host 测试工具，生产固件本来已声明该依赖。

## 二次审查：CPU 回退失败（2026-12-23）

额外故障注入确认：开启深层状态后配置保存失败，且内核拒绝将某个深层状态恢复为禁用时，原 restore 仍会把 WFI 恢复为禁用。结果为 WFI=禁用、一个深层状态=启用，形成仅能掉电的空闲组合。

MU300 和 E5 已修正：深层状态未完整恢复且仍有非禁用/不可读节点时，不再关闭本次事务已启用的 WFI；返回原操作失败并明确 rollback=false。正常应用、完整回退和用户设置保存不变。Pro 不运行这份 UMS9620 CPU 空闲控制，未硬套此改动。

- 修复前新用例实际失败，观察到 CPU0 状态 [1,0,1]（disable 值）。
- 修复后为 [0,0,1]，操作失败且 rollback=false，WFI 保持可用。
- MU300 CPU/逐次写入顺序 9 项通过；E5 CPU 6 项通过。
- 更新后程序再次通过真实差分生成、连续应用、中断回退与手动回退；三仓库静态检查和普通镜像配置保留检查通过。
- 日志标签：review-cpu-rollback-before、review-cpu-rollback-final、review-e5-cpu-final、review-delivery-final。没有进行硬件试验、内核编译或固件打包。
