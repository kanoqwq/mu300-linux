# 内置／外置卡切换的原厂核对与射频完成确认

日期：2026-11-19。此项修改不重启调制解调器，不改 GPIO 拓扑、卡源编号、
射频权限、单／双待策略、AT owner 或自动事件入口。

## 实际原厂证据

| 产品 | 本机已有原厂资料 | 核对的方法 |
| --- | --- | --- |
| V50 / MU3351 | V50_V1.0.0B15，Android 13，20250527.235207 | UniSubscriptionInfoUpdater 的 dealWithFourSimSwitch / dealWithThreeSimSwitch / handleMessage；VendorTelephonyManager.setProtocolStack |
| U30 Pro / MU5358 | U30Pro_AIV1.0.0B05，Android 15，20260528.145811 | VendorSubInfoUpdater 的 dealWithTwoEsimAndOnePsimSwitch；VendorTelephonyManager.setProtocolStack |
| F50 Pro / MU3356 | F50ProV1.0.0B22，Android 15，20260321.130936 | VendorSubInfoUpdater 的 dealWithTwoEsimAndTwoPsimSwitch / dealWithTwoPsimSwitch / handleMessage；VendorTelephonyManager.setProtocolStack |

V50 资料提取记录位于既有调查目录 `work/v50-card-topology/stock-evidence.json`；
Pro 拓扑依据分别在 `devices/u30pro/board-topology.json` 和
`devices/f50pro/board-topology.json`。这些路径记录证据来源，不是构建输入。

三款实际 `vendor-telephony-framework.jar` 的 SHA-256（仅用于证据追溯，
绝不用于限制运行版本）：

- V50：`b5189f6e42a4f8b6d97f0bdffc82074498a572af68e04eff752ac74c6031bef7`
- U30 Pro：`431b1b803be54752b2a775bfce72243a8287b6a36f286af64bb69daa657482b8`
- F50 Pro：`131411217d088d325457738a5bb8dec49c92309e8d4761707d89654cd09890a4`

实际二进制中的 setProtocolStack(false) 是先按槽位 SPACTCARD 选择上下文，
SFUN=5 关闭协议栈，再 SFUN=3 关闭 SIM。切 GPIO 后，卡源切换方法投递
延迟 5000 ms 的事件；setProtocolStack(true) 是 SFUN=2、随后 SFUN=4。
原厂还按有卡状态和单／双待策略决定是否启用目标、关闭另一栈。
MU3356 外置卡 1/2 的物理编号与逻辑栈交叉，沿用独立拓扑，不套 MU5358 表。
原厂 Manager 还在操作结束后选回 SPACTCARD=0；当前实现每条控制命令都显式
选择目标上下文，继续使用各操作原有 owner／队列，不照抄全局上下文复位，
也不将控制命令搬到唯一 URC 入口 NR0。

## 确认的源码缺口与修复

现有物理卡源事务的关栈、SIM 上下电、GPIO、5 秒延迟和配置回放顺序与
上述基础流程一致，没有发现普遍漏发 SFUN=4。确认的缺口在完成判断：
SFUN=4 最终返回 OK 后，没有读取 CFUN，便继续逻辑选卡、保存新卡源。

离线模拟“SIM 已就绪、SFUN=4 返回 OK，但 CFUN 仍为 0”，旧代码在三款
模型上均返回成功、保存新卡源；模拟延迟开启时也没有等待完成。
这证明事务会错误报告完成，尚不证明用户报告的实机为何停在 CFUN=0。

修复在原 RF mutex 和原按槽位选择的 AT owner 内，SFUN=4 后限次查询
CFUN，只有 CFUN=1 才继续。等待沿用现有 mobile-data 的 30 次启动检查
预算，正常即时就绪只增加一次查询；静默／无法解析立即失败。不重发复位
序列，不等待信号格数或注册成功，弱信号／欠费不阻止已就绪卡的选择。
若射频未恢复，调用原事务回退旧卡源；回退失败仍保留 incomplete 标记并
明确报错，不保存成功或假装 WAN 已恢复。

关闭射频的卡源配置以及开机阶段仍由原策略处理，不擅自开启射频。物理
换卡还一并清除旧卡的 C5GREG 快照（slotN-nr.json），避免沿用旧 NR 注册状态；
不清短信、流量、APN、锁频设置或用户数据。

## 验证边界

### 2026-12-12：启动与回退期间的短暂无应答

用户反馈 Pro 屏幕偶发未就绪，随后网页切卡灰显，未取得该台故障现场。
离线用真实物理切卡脚本复现了一条相同结果的失败链：SIM 上电后的 CPIN
查询一次无应答就退出等待；回退时再遇一次无应答，事务保留
`*-switch-incomplete`，物理状态持续报告 `ready=false`。这能解释灰显，
但不能据此认定未知用户设备只有这个根因。

CPIN 等待现在将传输失败计作本轮未就绪，继续原有最多8次尝试；CFUN 启动
等待也在无回复时继续原有最多30次尝试，非空异常读回仍立即失败。
不增加常驻轮询、AT owner 或调制解调器重启，不改变 SFUN／GPIO／锁定回放顺序。
回退仍必须由原事务实际核验成功才清除未完成标记；持续失败不会伪装成就绪。
Pro 公共脚本覆盖 U30 Pro、F50 Pro；MU300 的 V50 同类等待同步修正。

另用 U30 Pro／F50 Pro 分别复现备用栈原卡为空的回退：目标选卡失败后，
Pro 原来按正常选卡要求旧空卡回答 CPIN，错误保留未完成标记。现在仅在受影响栈
不是原上网栈时，复用既有 `--pair-route` 恢复备用卡源，允许它保持原有无卡状态；
随后仍由原逻辑选卡所有者核验、恢复原上网卡和WAN。原来正在上网的物理卡源
继续走完整 CPIN／RF 核验，不能将该豁免用于活动栈。V50 原有回退已允许空备用栈，
本轮补上同样的活动栈区分，防止持续失败时误报告已恢复。

新增 `tests/test_physical_sim_readiness.py` 注入启动 CPIN、射频 CFUN 和回退
时的传输中断，检查最终物理状态、持久选择、WAN及互斥清理；持续失败单独
检查尝试上限和未完成标记保留。测试使用模拟 AT／GPIO／netifd，不是实机验收。
本轮未部署、未打包。

最终回归回执集中在 E5 工作区
`out/build-logs/sim-readiness-final-20261212/`：
Pro 9项（五类故障注入、三项实际屏幕 C／feed／shell 适配器、一项真实 OTA）
及实际网页 JS 回归全部通过；MU300 6项（五类故障、一项真实 OTA）全部通过。
故障注入均覆盖 dash、bash、BusyBox ash；Pro共54个卡源／shell子场景，
V50共27个。网页额外验证 `ready=false → true` 后原控件自动恢复可点，
无需重载页面；差分包含首次／后续更新与回退，保存用户配置与数据。
另有 Pro 原有物理射频三项回归通过，日志为
`out/build-logs/20261212-143649-pro-sim-readiness-final-471/command.log`。
中间失败日志保留：Pro 的 `pro-sim-readiness-before` 和
`pro-sim-empty-peer-before` 任务分别复现短暂无应答及空备用卡回退误判；
MU300初次通用夹具错误地要求所有卡源失败都必须保留标记，后按原上网栈／
备用栈区别修正预期，未通过放宽活动栈核验来让测试通过。

`tests/test_physical_sim_rf.py` 运行真实 shell 切卡事务，外部 AT/GPIO/
netifd 为离线夹具：覆盖延迟 RF 就绪、接受请求但未开启、失败回退、内外
双向切换。原有机型测试继续覆盖 GPIO／逻辑栈映射、手动关闭 WAN、单／
双待、首次 SIM2 启用、关闭射频的卡源配置和开机不提前开启 RF。

这轮未连接设备、未切实体卡、未刷写。用户实机反馈的根因和各批次卡片
兼容性仍须用故障机日志验证，不能将这些离线测试称为实机修复确认。

本轮结果：MU300 原有 V50 的 30 项通过，新增 3 项在修正夹具执行方式后通过；
Pro 的新增用例与相关原有用例共 13 项通过，均覆盖 dash、bash、BusyBox ash。
日志保存在各仓库 out/build-logs：MU300 的
20261119-101010-physical-sim-rf-regression-54051（原有 30 项通过，新增夹具权限错误）、
20261119-101354-physical-sim-rf-final-71588（新增 3 项通过）；Pro 的
20261119-101450-physical-sim-rf-pro-final-73756（13 项通过）。
