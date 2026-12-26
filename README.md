<div align="center">

# MU300 · OpenWrt

**让中兴 F50、V50、U30 Air / M3 运行 OpenWrt**

5G 网络 · 网页看板 · 双卡管理 · 蓝牙网关 · 双内核发行

[固件下载](#固件下载) · [功能介绍](#功能介绍) · [安装与更新](#安装与更新) · [构建与开发](#构建与开发) · [更新记录](CHANGELOG.md) · [问题反馈](https://github.com/kanoqwq/mu300-linux/issues)

</div>

## 项目简介

为 MU300 系列随身 Wi-Fi 维护的 OpenWrt 固件，保留 Android，
通过网页管理蜂窝网络、无线热点、蓝牙、SIM 卡和设备设置。

本仓库基于 [dikeckaan/mu300-linux](https://github.com/dikeckaan/mu300-linux)
继续开发，维护分支为 **`minikano-openwrt-feats`**，以 OpenWrt 的日常使用体验为重点。

## 固件下载

**[夸克网盘 · op系统](https://pan.quark.cn/s/c5627a401fca)**　提取码：`Z14a`

选择 **`mu300-openwrt-*.zip`**，安装工具随完整包提供。
同一条内核发行线的 MU300 包支持下列机型，由安装器及系统识别具体硬件。

## 支持机型

| 机型 | 型号标识 | 电池 | 适配说明 |
| --- | --- | --- | --- |
| **F50 / MU300** | F50 / MU300 | 无 | USB 供电，支持蜂窝网络、热点与指示灯管理 |
| **V50** | MU3351 | 无 | 支持按板型区分卡源、切卡与功能键设置 |
| **U30 Air / M3** | U30 Air / MU5352 | 有 | 增加电池、充电、NFC、按键与 Wi-Fi 自动休眠管理 |

以上为 **Unisoc T760 / UMS9620** 系列。SIM 卡源、充电芯片及存储配置随板型不同。
U30 Pro / F50 Pro 使用独立固件，请前往 [Pro 系列仓库](https://github.com/kanoqwq/u30pro_openwrt)。

## 功能介绍

| | 功能 |
| --- | --- |
| **网页看板** | 信号、实时网速、流量、温度、CPU、内存与客户端信息，支持桌面及手机访问 |
| **蜂窝网络** | 4G / 5G 联网、IPv4 / IPv6、频段与小区锁定、射频开关、数据漫游 |
| **SIM 管理** | 双卡切换、适配机型的物理卡源选择、PIN / PUK 解锁、剩余次数、PIN 开关与修改 |
| **Wi-Fi 与 USB** | 2.4 / 5 GHz 热点、USB 网络、USB 模式管理；OTG 功能按机型提供 |
| **蓝牙** | 网页扫描、配对、连接、BLE 与串口操作、网关及实验广播；默认关闭 |
| **短信** | 短信收发、会话管理与转发 |
| **流量管理** | 按卡统计、套餐与余量、流量告警、达量断网、报表及定时重启网络 |
| **设备管理** | CPU 调频、电压偏移、温控、指示灯与支持机型的按键自定义 |
| **U30 Air / M3** | 电池与充电管理、NFC Wi-Fi 标签、空闲 Wi-Fi 休眠；充电时不自动休眠热点 |
| **安装与更新** | Windows / macOS / Android 工具、TF 卡及内置存储安装、Diff Studio 与网页系统补丁 |

## 双内核发行

系统基于 **OpenWrt 25.12.5**，提供两条内核发行线：

| 发行线 | 当前内核 | 固件文件名后缀 |
| --- | --- | --- |
| **6.18** | Linux 6.18.54 | `-k6.18.54.zip` |
| **7.2** | Linux 7.2.8 | `-k7.2.8.zip` |

两条发行线共享维护分支的软件功能，内核和模块各自配套。
实际版本以下载包文件名及更新记录为准。

## 界面预览

### 网页看板

![U30 Air 实机看板：蜂窝信号、实时网速、流量、温度与设备状态](docs/images/screenshots/dashboard.png)

<details>
<summary>电池管理 · 电量历史与充电设置（U30 Air / M3）</summary>

![U30 Air 电池管理：电量、充电状态、历史曲线与充电上限](docs/images/screenshots/battery.png)

</details>

<details>
<summary>短信转发 · 来电提醒与电源通知</summary>

![短信转发：按 SIM 配置、Webhook、消息筛选、来电提醒与电源通知](docs/images/screenshots/sms-forwarding.png)

</details>


## 安装与更新

### 首次安装

1. 下载并解压 MU300 完整固件 ZIP，先阅读包内 **`START-HERE.md`**。
2. 运行对应平台的安装工具，按提示连接已具备所需 root 与启动条件的设备。
3. 选择安装方式，核对设备备份、分区计划及数据影响后再继续。

提供 **Windows、Apple Silicon macOS 和 Android** 安装工具。
支持 TF 卡与内置存储等安装方式，具体条件由安装器检查。
内置独立分区安装优先使用可用空间；需要调整 Android 数据分区时，会明确提示数据影响。

安装器按本机情况识别 Android / OpenWrt 槽位，处理配套启动镜像与恢复副本。
请通过包内工具安装，不要直接套用普通路由器的 `sysupgrade` 镜像或手动互刷启动文件。

### 日常更新

可在网页 **系统补丁** 中生成、导入和检查差分包，也可使用 **Diff Studio**。
差分更新保留用户配置、插件和数据；完整固件 ZIP 与差分补丁请按工具提示使用。

首次安装默认账号／密码为 **`root` / `root`**，请登录后修改。
保留配置更新沿用已有密码，管理地址以安装器提示及当前 LAN 配置为准。

## 构建与开发

克隆维护分支并获取共享安装器子模块：

```sh
git clone -c core.autocrlf=false --branch minikano-openwrt-feats --recurse-submodules https://github.com/kanoqwq/mu300-linux.git
cd mu300-linux
```

构建与打包统一使用 **`tools/build-release.py`**，支持 `mu300-6.18`、`mu300-7.2` 与 `all`。
准备好文档要求的构建输入后，在 Linux / WSL 中检查、组包：

```sh
python3 tools/build-release.py check --profiles all
python3 tools/build-release.py package --profiles all
```

这些命令检查并使用已登记的构建输入；不会自动从零编译所有依赖。
完整流程、输入配置及内核构建步骤见下方文档。正式产物位于 `release/`。

## 文档

- [更新记录](CHANGELOG.md)
- [本地构建与打包](docs/LOCAL-BUILD.zh-CN.md) · [内核与系统构建](docs/BUILD.md)
- [安装工具使用指南](https://github.com/kanoqwq/openwrt-tools/blob/e59c3f3bc4341fbbe45cf1529031d35c0a5e3c25/GUIDE.md) · [安装方式与技术说明](desktop/README.md)
- [V50 硬件适配](docs/V50-MU3351-20261014.zh-CN.md)
- [U30 Air 硬件适配](docs/U30AIR-UPSTREAM-20261015.zh-CN.md)
- [新机型适配与原厂行为核对](docs/NEW-DEVICE-STOCK-ADAPTATION.zh-CN.md)

## 来源与致谢

感谢 **[dikeckaan](https://github.com/dikeckaan)** 的
[mu300-linux](https://github.com/dikeckaan/mu300-linux) 项目，以及上游作者与社区贡献者的
内核移植、驱动适配、测试和问题反馈。本维护分支在其基础上继续开发。

安装器与差分更新工具由 [openwrt-tools](https://github.com/kanoqwq/openwrt-tools)
提供，通过 Git 子模块固定版本引用。

内核与驱动保留原作者版权及 GPL-2.0 等许可证；脚本、工具和文档按各文件的许可证发布，
仓库许可证见 [LICENSE](LICENSE)。原厂固件及组件的权利归各自所有者，相关资料见
[stock/README.md](stock/README.md)。
