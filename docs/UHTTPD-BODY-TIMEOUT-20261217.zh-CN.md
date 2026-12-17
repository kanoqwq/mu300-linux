# uhttpd 不完整请求体超时与监听器计数修复

## 已确认的问题

收到完整请求头后，`client_parse_header()` 取消请求头的超时，但旧的
`client_poll_post_data()` 没有在请求体尚未完整时重新设置截止时间。
未发送完的 Content-Length／chunked 请求可以一直占用连接槽；达到
max_connections 后，本机 HTTP 请求也不能得到响应。

这与 12 月 12 日修复的 ubus SSE 引用泄漏是两个问题。隔离 ARM64 容器中，
官方 `2026.11.05~93b05e0b-r3` 在 network_timeout=2 时，半截 POST 等待
3.2 秒后仍未关闭，确认之前升级官方 uhttpd 并没有覆盖此缺陷。

同时，`uh_poll_listeners()` 会对已经 blocked 的 listener 再次执行接收回调；
再次满连接时 `uh_block_listener()` 重复增加 n_blocked，随后解锁仅减一次。
该计数缺陷与请求体卡住分开处理，不把它描述成全部 HTTP 卡死的原因。

## 修复及交付

- 原样回移 [上游 PR #50](https://github.com/openwrt/uhttpd/pull/50) 的
  `2060df7cc6561320985f6f1cf9a84c4907d02da8`：在 DATA 状态请求体不完整时
  重设 network_timeout，完整接收后在调用 data_done 之前取消该截止时间。
- `uh_block_listener()` 对已经 blocked 的 listener 直接返回，保持计数幂等。
- 继续使用 uloop 的事件和原有超时，不增加运行时后台程序，不扩大连接上限，
  不设置周期性重启，也不关闭 SSE。
- `openwrt/uhttpd/` 保存官方 93b05e0b 配方和两项补丁，APK release 为
  r1001。源码版本和下载摘要用于构建完整性，未增加设备或固件运行时白名单。
- `build-uhttpd.sh` 复用既有 e5-openwrt-src SDK 和互斥锁，一次构建主程序及
  ubus、ucode、Lua 插件。`tools/build-layout.json` 登记共享 APK 目录；
  `uhttpd-state.py` 校验输入、版本及文件摘要，已匹配时复用，不重复编译。
- `upgrade-uhttpd.sh` 在准备根中通过本地 APK 索引升级主程序和已有插件。
  没有安装过的 Lua／ucode 插件不会因为本修复而启用。命名包约束避免直接
  `apk add file.apk` 产生额外精确版本 world pin；HTTP 原配置、证书和私钥保留。
  安装时禁用目标服务脚本及 commit hooks，没有全局 apk upgrade。
- 三仓库全新根构建均接入；E5 按机型组装和 Pro 复用维护根时也接入。
  修复后的二进制和真实 APK 数据库沿原有普通更新、差分事务交付；没有修改
  安装器子模块或内核包身份策略。已发布的旧 ZIP 不会自动改变。

## 六组离线回归

`openwrt/tests/uhttpd-body.py` 使用真实 ARM64 uhttpd、ubusd、rpcd 和 ubus
插件，仅监听隔离容器的回环地址，不暴露主机端口，不访问设备。

1. 负对照：官方 93b05e0b-r3 在 network_timeout=2 后仍保留半截 POST。
2. 修复后分别验证仅发送请求头、部分 Content-Length body、部分 chunk、
   未完成 trailer；约 2 秒关闭。相同用例覆盖 HTTP 和 HTTPS。
3. 分段上传 192 KiB，总耗时超过 network_timeout；持续进展时上传成功。
   请求体完整后 CGI 延迟 3 秒仍可完成；完整 chunked POST 正常进入处理。
4. 连续八轮各占满 32 个连接槽，共 256 条未完成请求。队列中的正常 HTTP
   请求在超时释放槽后成功，无需重启；各轮后检查文件描述符没有累计增长。
5. SSE 在请求体超时之外继续保持连接，正常 HTTP 仍可访问；另复跑原有
   `uhttpd-sse.py` 的断开、对象移除、租期重连、鉴权和可选插件配套回归。
6. APK 再次准备幂等，原 HTTP 配置、证书和 world 保持不变。实际生成并应用
   差分，回退、重新应用和后续更新，另经过本仓库普通更新的配置保留路径。
   保留无关用户插件、约束、Wi-Fi 设置及用户文件。

`uhttpd-listener.py` 提取已编译源码中的实际两个 listener 函数编译执行：
旧实现负对照失败，修复实现完成 10,000 轮双监听器满槽／回收，最终计数为零。

这些是软件链路回归，不是连续七天的实机验收；本次未部署设备，也未重新生成
完整固件 ZIP。后续打包会从已登记的修复 APK 组装。

## 本地复现入口

```sh
python3 tools/build-release.py run --workspace /home/kano/openwrt-build \
  --label uhttpd-build -- sh openwrt/build-uhttpd.sh
python3 tools/build-release.py run --workspace /home/kano/openwrt-build \
  --label uhttpd-body -- python3 openwrt/tests/uhttpd-body.py
python3 tools/build-release.py run --workspace /home/kano/openwrt-build \
  --label uhttpd-sse -- python3 openwrt/tests/uhttpd-sse.py
```

Pro 本机继续显式追加 `--config tools/build-layout.local.json`。需要写入既有
root 所有的构建工作区时用 sudo，workspace 保持上述显式路径。

## 本轮验证记录

- E5 HTTP／HTTPS 六组：`out/build-logs/20261217-122833-uhttpd-body-final-733056/command.log`。
- Pro HTTP／HTTPS 六组（Pro 仓库）：`out/build-logs/20261217-123507-pro-uhttpd-body-final-735017/command.log`。
- MU300 HTTP／HTTPS 六组（MU300 仓库）：`out/build-logs/20261217-123906-mu-uhttpd-body-final-735819/command.log`。
- 共享 SSE／可选插件／交付（E5 仓库）：`out/build-logs/20261217-123223-uhttpd-sse-final-734230/command.log`。
- 共享监听器计数（E5 仓库）：`out/build-logs/20261217-122251-uhttpd-listener-test-732035/command.log`。
- 独立目标根 `/target` 本地 APK 索引及幂等（E5 仓库）：`out/build-logs/20261217-124102-uhttpd-target-staging-736520/command.log`。

最终共享构建日志在 MU300 仓库的
`out/build-logs/20261217-123824-mu-uhttpd-build-path-735731/command.log`。
构建路径检查修正前后，四个 APK 的摘要均未改变；主程序 APK SHA-256 为
`903e99fa580371ce08ba015fc080da6625faa228c233403f5b2618fa78ae9905`。
三仓库校验同一套产物，通过登记路径复用，没有复制另一套 SDK 或内核。
