# 物理切卡后的 WAN 恢复

## 已确认的源码缺口

物理卡源控制器在切换前保存 WAN 的 autostart，然后 ifdown。旧 SIM 未就绪时，mu300cell 可能已将 netifd 协议标为 available=false；切卡后只有 ifup，不能解除这份旧等待。嵌套的逻辑选卡控制器看到的是外层 ifdown 后的 autostart=false，所以按既有语义不主动恢复 WAN。

该缺口已用保留真实 netifd 语义的离线夹具复现：目标卡保存成功但 WAN 仍不上线。它可以解释“屏幕切卡没网、重启恢复”，并不等于已经在反馈者机器上确认全部原因。

## 修正范围

- 在原外层事务恢复 WAN 的位置，先读 netifd；仅旧状态 available=false 时发送原有 notify_proto action=5 available=true，再 ifup。
- 仍以切换前保存的 autostart 为准。用户手动关闭数据或达量断网时不启动 WAN。
- 成功、失败回退、等待断网失败后的恢复均使用相同顺序。
- Pro 的共享物理切卡、F50 Pro 卡源组合、U30 Pro ucode 卡源组合，以及 MU300 的同类 V50 物理切卡路径同步处理。
- 不改变 SPACTCARD、AT owner/通道、SFUN、模式初始化、射频权限转移、早期配置回放、互斥锁或失败回退顺序；不增加基带重启。

## 验证

首次复现记录：Pro `out/build-logs/20261207-112755-u30pro-screen-switch-reproduce-299021/command.log`，目标已选中但 up=false，测试按预期失败。

共享卡源与逻辑选卡原有 75 项测试通过；另有实际宿主 ucode 的 U30 Pro 卡源组合、单射频/关闭数据意图、错误回退、C 菜单确认和屏幕事件测试。新增回归覆盖 unavailable + 原 autostart true/false，以及两种 Pro 卡源组合。

Wi-Fi 自动休眠终检矩阵同时记录菜单与新切卡回归。完整信息见 `docs/WIFI-AUTO-SLEEP.zh-CN.md`。本轮尚未在设备上切卡验收；没有更换设备脚本或要求用户重启。

MU300 补充回归：`20261207-122217-physical-sim-wan-preserve-rf-intent-372938` 的 8 项测试通过，覆盖单射频来回切换、目标缺卡、射频开启失败回退、手动断网、保持双射频和竞争切卡。
