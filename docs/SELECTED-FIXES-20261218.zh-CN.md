# 2026-12-18：配置保留、热点导入与 SIPA 修复

本轮修改源码并完成离线检查；本次提交不包含新固件 ZIP，也未部署设备。更新记录见 [changelog](CHANGELOG-20261218.zh-CN.md)。

- 扩散检查 Pro #20：本仓库已有显式 slot 绑定的流量表单。本轮保留实现，并扩展浏览器回归到自动跟随上网卡、弹窗期间切卡、延迟响应与错误恢复；桌面和手机尺寸通过。
- 扩散修复 [Pro PR #18](https://github.com/kanoqwq/u30pro_openwrt/pull/18)：90-mu300 按已有初始化标记区分首次启动与保留配置更新，保留 LAN、APN、时区、用户 LED／网络策略。保留 F50 Wi-Fi 灯默认亮度 55。
- 扩散修复 [Pro #21](https://github.com/kanoqwq/u30pro_openwrt/issues/21)：热点名称／密码使用独立 UCI 参数，支持单引号；成功提交后才落初始化标记。Android 名称与密码一次 XML 解码，保持字面的 &quot;，并将首次导入默认国家码与现有 CN 默认保持一致。不覆盖已有用户无线配置。
- 扩散检查 Pro PR #22：本仓库 build-rootfs.sh 已准备选定路径的 uhttpd，无需重复修改。

## SIPA

采纳 [dikeckaan/mu300-linux PR #577](https://github.com/dikeckaan/mu300-linux/pull/577)，感谢 6jjvv6c56r-droid 的定位和社区实测。

共享 sprd_modem/sipa_v3 源码供 6.18／7.2 两条构建线使用：只在 IP 长度 8 mod 16 时追加四个零字节，保留原 IP 长度；在获取校验和指针前处理缓冲扩展，BUSY 时撤回尾部填充，成功统计仍使用原始字节数。保留 tx_tail 开关，tx_tail_count 为成功提交的原子计数。

**按维护者最后指示，未进行 SIPA 功能、性能或实机测试，也未重新加载设备模块。** 后续正式组包必须正常重编相关模块；本轮没有新 Image／模块或固件包。没有将此补丁套到 Pro。

## 验证

6 项首次启动／保留配置回归通过，含真实 UCI 第二次运行不改写用户设置；特殊字符真实 UCI 热点导入、Android SSID／PSK 一次 XML 解码、安装脚本语法检查通过。

三仓库共性及 Pro 验证矩阵见 Pro 仓库 `docs/SELECTED-FIXES-20261218.zh-CN.md`。E5 使用自己的配置标记和安装接口，未用 MU300 的配置实现替代。

本轮开始时已有的 EDMA/Wi-Fi 修复保留原样，不以它们冒充 SIPA 测试证据。

提交前复核：`out/build-logs/20261218-155130-precommit-review-3362/command.log` 中 15 项功能用例通过，无跳过；末尾 Git 检查因 WSL 无法解析 Windows worktree 路径失败，已在 Windows 本仓库补做 diff 检查通过。桌面/手机双卡浏览器回归通过。
