# 上游 issue／PR 缺陷筛选（2026-12-11）

审查对象：[dikeckaan/mu300-linux](https://github.com/dikeckaan/mu300-linux)。
六页 `issues?state=all` 快照共 **569 项：113 个 issue、456 个 PR**，
其中开放 7 项、关闭 562 项；也包含未合并 PR 和目标不是 main 的 PR。
上游 main 为 `c488e1b55c0d3188953ff84f6a76555df0a95ff0`，
本地为 `minikano-openwrt-feats` 的 `aedb8e6c`，并计入现有未提交修正。
快照在 UTC 12 月 10 日采集，本地新加坡时间 12 月 11 日完成记录。

逐项索引见 [JSON](UPSTREAM-BUG-AUDIT-20261211.index.json)。
筛选标题／正文，再针对候选提取 113 份补丁，与本地源码、既有移植记录及正式交付路径核对。
这不是对全部 456 个 PR 每一行代码的安全审计；`not_selected` 表示没有确认应新增的修复，
不表示上游报告必定无效。原始正文、候选补丁和复现程序保存在忽略的
`work/upstream-audit-20261210/`，没有作为生产构建输入。

本轮只审查和记录，**没有修改生产源码、打包、提交／推送或操作设备**。

## 已有直接证据，建议优先补的四类

### 1. 短信／USSD 的补充平面字符编码错误

来源：[issue #507](https://github.com/dikeckaan/mu300-linux/issues/507)、
[PR #517](https://github.com/dikeckaan/mu300-linux/pull/517)、
[未合并 PR #523](https://github.com/dikeckaan/mu300-linux/pull/523)。

MU300 和 Pro 的 `rootfs/overlay/opt/mu300/lib/sms-pdu.awk` 仍把 UTF-16 的
两个代理项分别转成 UTF-8；旧命令行 PDU 编码也把超过 U+FFFF 的字符当一个 16 位单元。
例如 `A😀👍` 实际解码为 `41 eda0bd edb880 eda0bd edb18d`，
正确值应为 `41 f09f9880 f09f918d`。旧 CLI 编码 😀 的尾部为 `1F600`，应为 `D83DDE00`。

本分支还存在上游补丁没有覆盖的另一条路径：`mu300-sms` 的 `ucs2_to_esc()`
已拼接代理项，却在生成四字节 UTF-8 前又减掉 65536，导致 😀 变成
`f0 8f 98 80`。只替换 AWK 文件仍会留下文本模式接收乱码。
网页发送使用另一套 UTF-16 编码，不能据此宣称它也全部无法发送 emoji。

建议修正两条解码路径及旧 PDU 编码／长度统计；保留原有短信存档、AT owner、
接收确认和多卡隔离流程。E5 使用独立 `e5/sms_pdu.py`，现有实现用 `utf-16-be`，
不能把这项缺陷直接扩散到 E5。

### 2. 蓝牙请求方提前断开，产生未处理异常

来源：[PR #542](https://github.com/dikeckaan/mu300-linux/pull/542)，
提交 `9521530d438f720a5541a1be38b84f57608df05d`。
该 PR 针对 `minikano-openwrt-feats`，不是 main；只检查 main 会漏掉它。

MU300 和 Pro 的 `openwrt/overlay/usr/lib/unisoc-bluetooth/daemon.py`
中 `Gateway.client()` 在响应时直接等待 `drain()`，随后 `finally` 又直接等待
`wait_closed()`。已用实际函数及本地假连接复现：前者抛 `ConnectionResetError`，
后者再抛未处理的 `BrokenPipeError`。下一条正常请求仍成功，**不能把它描述为后台必然崩溃**。

只处理写响应／收尾时的对端断开即可；其他操作异常保留原有错误处理。
不改变蓝牙连接、扫描、配对、超时或重试策略。

### 3. `/run` 按 tmpfs 默认权限挂载

来源：[PR #453](https://github.com/dikeckaan/mu300-linux/pull/453)。
MU300 的 `boot/init`、Pro 实际使用的 `devices/u30pro/init`、E5 的 `boot/init`
均仍是 `mount -t tmpfs tmpfs /run`。该 tmpfs 后续交给正式系统使用。
主机独立 mount namespace 中执行同样的命令，实测默认模式为 **1777**，不是 0755。
这使非 root 进程可以预占服务打算放在 `/run` 下的锁／状态名称。

建议只修正这些实际启动入口的挂载权限为 root 的 0755；
服务需要的专用可写子目录仍由各服务按既有用户和权限创建。
不改 `/tmp`，不对用户数据做递归权限修改。

### 4. MU300 正式包保留了宿主 UID 和不正确的脚本模式

来源：[PR #558](https://github.com/dikeckaan/mu300-linux/pull/558)、
[#560](https://github.com/dikeckaan/mu300-linux/pull/560)。
本地 `openwrt/build-rootfs.sh` 仍使用保留宿主属性的 `cp -a` 收录代码，
最终归档没有修正这部分固件文件的归属。

已直接读取正式包 `release/20261208-203440-mu300-reviewed-release-545920/`
下 `r20261208.203512-g2160662c-s90617795-k7.2.8.zip` 的 rootfs：

| 固件文件 | UID:GID | 模式 |
| --- | --- | --- |
| `opt/mu300/bin/mobile-data` | 1000:1000 | 0777 |
| `etc/init.d/mu300-atd` | 1000:1000 | 0777 |
| `usr/libexec/unisoc-modem/cell` | 1000:1000 | 0755 |
| `usr/lib/unisoc-bluetooth/daemon.py` | 1000:1000 | 0644 |

这是包本身的证据，不是“上游 CI 出过错，所以猜我们也有”。
但我们更新器的信任流程与上游不同，**不能照搬其“更新一定被 release.pub 拒绝”的症状**；
本轮也没有读取用户设备上的最终 owner。

抽查现有 F50 Pro 正式包，对应脚本是 root:root、0755，蓝牙代码是 root:root、0644。
E5 为 ext4 载荷，此轮没有展开其交付镜像做相同 owner 验收。

建议仅在固件代码进入构建根时规范 owner 和脚本／数据权限；
不清洗整个系统的账户，不改 APK 系统用户，不递归改用户插件和数据的归属。

## 有价值，但不能计作本机已复现的两项驱动候选

| 来源 | 本地缺口与处理边界 |
| --- | --- |
| [#503](https://github.com/dikeckaan/mu300-linux/pull/503)／[#515](https://github.com/dikeckaan/mu300-linux/pull/515)：Marlin3 LE 隐私地址连接 | 现有维护补丁只有默认 link policy 修正，没有这组地址解析修正。上游报告 controller 开启解析后把某些 RPA 上报为全零身份地址，扫描白名单不匹配。它将解析交回主机，并配套修正 host-resolved RPA 的扫描过滤。值得按实际两条内核编译输入核对并移植；本轮没有做真实 BLE 私有地址连接试验，也不能把 Pro 的 AIC 控制器算成同款问题。 |
| [#546](https://github.com/dikeckaan/mu300-linux/pull/546)：F50 主机模式 USB 3 插头方向 | 本地仍默认取开机 AON USB_SW，只有诊断 override，没有此 PR 的 F50 主机 CC 自动选择。上游有一面识别、另一面无设备的测试记录。本地已有 DWC3 停链后提交方向的时序，若补应接入该路径，不能照搬一个可能在活动链路中翻转 TCA 的独立 worker，也不扩展到 U30 Air／Pro。 |

## 已排除的主要重复项和不适用项

- [#527](https://github.com/dikeckaan/mu300-linux/pull/527)：实际 bridge/VLAN 入端口 flowtable，本分支已有 `tools/stage-flow-offload.py`。
- [#534](https://github.com/dikeckaan/mu300-linux/pull/534)／[#557](https://github.com/dikeckaan/mu300-linux/pull/557)：已有 SIPA 生命周期修复，加上本轮前已补的两处缺口；见 `SIPA-PR557-20261210.zh-CN.md`。
- [#524](https://github.com/dikeckaan/mu300-linux/pull/524)、[#543](https://github.com/dikeckaan/mu300-linux/pull/543)、[#549](https://github.com/dikeckaan/mu300-linux/pull/549)／[#550](https://github.com/dikeckaan/mu300-linux/pull/550)：国家码重放、日志双通道排空和完整 ucode 值校验，已在 12 月 9 日修复并记录回归。
- [#495](https://github.com/dikeckaan/mu300-linux/issues/495)／[#571](https://github.com/dikeckaan/mu300-linux/pull/571)：本地已有多行 CGCONTRDP IPv4／IPv6 解析和实际获配协议族处理。不是直接套其旧 `fetch_addr` 替换。
- [#539](https://github.com/dikeckaan/mu300-linux/pull/539)：本地 collector 没有它新增的同步 `imei-diag` 读取路径，不引入另一套 diag reader／锁接管机制。
- [#542](https://github.com/dikeckaan/mu300-linux/pull/542) 已单独确认，避免被“不是 main 上的代码”误排除。
- [#568](https://github.com/dikeckaan/mu300-linux/pull/568)：其故障位于上游 `carry tarlink` 差分流程；我们的正式 diff 使用共享安装器事务及父目录处理，不因遗留 `vendor-overlay.py` 看起来相似就再加一套修复。
- [#487](https://github.com/dikeckaan/mu300-linux/pull/487)／[#518](https://github.com/dikeckaan/mu300-linux/pull/518)：共享安装器的 F2FS superblock 比较已处理版本字符串及 checksum 差异。
- [#469](https://github.com/dikeckaan/mu300-linux/pull/469)：上游 `sprd_dvfs` 新模块不在当前 MU300 模块源码／加载清单中；不为修它而新增 DDR 调频功能。
- [#544](https://github.com/dikeckaan/mu300-linux/pull/544)：新增未使用电源域关闭驱动，涉及板级供电和时钟控制器删除。本轮不把它当作可直接导入的小修，更不能用于有屏幕／相机的 E5／Pro。
- [#429](https://github.com/dikeckaan/mu300-linux/pull/429)：特定浏览器扩展覆盖 `window._` 的兼容问题。未确认本机用户触发，不因此改写官方 LuCI 核心翻译逻辑。
- [#496](https://github.com/dikeckaan/mu300-linux/issues/496)、[#498](https://github.com/dikeckaan/mu300-linux/issues/498)、[#573](https://github.com/dikeckaan/mu300-linux/issues/573)：报告／日志不足以认定本分支有同一根因；不据此增加发送延时、扩大环、固定周期重拨或关闭 panic。
- WPA3 功能移除、内核版本迁移、RPS 性能策略、整机 suspend、NFC 登录保护、安装 OpenClash、生成 capability APK 等均排除；保留既有硬件能力及 armsr 软件包策略。

## 验证和后续边界

复现入口 `work/upstream-audit-20261210/reproduce.py` 通过受锁日志入口执行：
`out/build-logs/20261210-161652-upstream-audit-repro-482/command.log`。
实际运行生产短信编解码、抽取生产 `Gateway.client()`，并在独立 mount namespace
验证 tmpfs 默认模式；没有打开蓝牙／AT／HCI 设备，没有发送短信。
归档归属检查结果另存 `package-ownership.json`。

建议先补上述四类、分别验证其真实调用和交付路径；两项硬件候选单独处理。
本轮没有将主机复现或上游作者的硬件结果称作我方实机验收。
