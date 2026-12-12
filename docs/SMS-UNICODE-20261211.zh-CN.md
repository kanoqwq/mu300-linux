# 短信 emoji 编解码修正（2026-12-11）

依据 [issue #507](https://github.com/dikeckaan/mu300-linux/issues/507)、
[PR #517](https://github.com/dikeckaan/mu300-linux/pull/517) 和
[PR #523](https://github.com/dikeckaan/mu300-linux/pull/523) 的问题与思路，
按本分支两条实际收信路径修正，未直接整份替换上游脚本。

## 源码范围

- `rootfs/overlay/opt/mu300/lib/sms-pdu.awk`：
  将有效 UTF-16 代理对合并后输出四字节 UTF-8；
  旧 PDU 命令行发送把补充平面字符编码成两个 UTF-16 单元，
  TP-UDL 继续按字节统计；孤立代理项／无法表示的标量输出 U+FFFD。
- `rootfs/overlay/opt/mu300/bin/mu300-sms`：
  文本模式的 `ucs2_to_esc()` 使用合并后的完整码点生成 UTF-8，
  修正多减 65536 导致的乱码，并统一孤立代理项处理。
  网页发送原有 UTF-16 编码、70 单元限制和事务顺序保持原实现。
- MU300、U30 Pro／F50 Pro 两仓库的上述文件同步修改。
  E5 使用独立 Python UTF-16 编解码路径，没有套用 AWK 修改。

没有新增运行时依赖、后台程序、定时器或配置项。既有短信和用户设置保留；
已存成乱码的历史消息不在本轮自动重写。

## 离线回归

新增 `tests/test_sms_unicode.py` 直接运行生产 AWK 及文本解码函数，
在可用的 awk／shell 上对照 Python UTF-16／UTF-8 标准编码结果。
修正前新增用例复现乱码和畸形 PDU，修正后通过。

实际短信调用路径还覆盖：

1. GSM7、中文、emoji、U+10000／U+10FFFF 边界和孤立代理项。
2. PDU 接收、USSD、文本模式接收，以及旧命令行 PDU 编码和 TP-UDL。
3. 多段短信乱序接收、每次调用退出后继续重组、重复投递去重。
4. 原始 PDU 经 spool → 导入 → 两张卡各自短信池 → 网页 RPC 列表／正文，
   保留已有消息，不读取真实设备。
5. FIFO 中的真实发送事务、SMSC、换行、锁释放：
   35 个 emoji 为 70 个 UTF-16 单元／140 字节；36 个在发 AT 前报超长。
6. 既有短信转发、历史消息屏障、卡槽隔离和 AT PDU 请求边界。

首次完整回归发现两个旧测试夹具与当前生产代码不一致，随后只修夹具：
历史过滤测试仍使用已废弃的 `blacklist_keywords`，改为调用当前真实
ucode 过滤器；PDU validator 抽取测试漏带生产 `whole()` 依赖，补齐抽取。
没有修改短信过滤器、modemd、AT owner 或任何其他审查项的生产代码。

最终结果：两仓库各 81 项，72 项通过、9 项因宿主缺少完整 socket／ubus
测试环境而跳过；跳过项不计为通过。没有做真实短信发送或硬件验收。

日志：

- 修正前：MU300 `out/build-logs/20261210-181725-sms-unicode-before-477/command.log`。
- Pro 最终：`out/build-logs/20261210-182602-sms-unicode-final-465/command.log`。
- MU300 最终：`out/build-logs/20261210-182735-sms-unicode-final-reviewed-469/command.log`。

## 交付

MU300 的 `openwrt/build-rootfs.sh` 和 Pro 的
`tools/u30pro-package.py sources` 继续从已修改的
`rootfs/overlay/opt/mu300` 收录同名固件文件。
后续完整包、普通更新和差分 OTA 使用既有文件清单交付，
无需新增服务或迁移用户短信池；本轮未生成新安装包，也未部署设备。
