# 网页 APK 安装默认允许未受信任签名

软件包页面调用官方 `/usr/libexec/package-manager-call`。固件组装时仅把
APK 的 `install` 分支从 `action="add"` 改为
`action="add --allow-untrusted"`，保留原脚本的参数处理、锁和错误返回。
不修改终端中的 apk，不改更新索引、升级、卸载、查询或 opkg 分支。
这是维护者明确选择的固件默认值，不改变包格式和依赖检查。

`tools/stage-package-manager.py` 在三仓库各自的完整镜像入口执行。
E5 的增量组包和 Pro 原生组包也显式调用，避免复用基础包时遗漏。
修改后的原有文件随普通镜像及差分更新交付，不新增设备端服务或后台改写任务。
上游脚本结构发生变化时，构建应重新审阅，而不是继续执行宽泛的 sed 替换。

离线回归：`python3 tools/tests/package-manager.py`，需 BusyBox ash 与 flock。
测试执行官方脚本的固定样本，将 apk/opkg 替换为仅记录参数的程序，不实际安装软件。
七项覆盖单行修改及重复组装、仓库/本地 APK、既有选项、其他 APK 操作、opkg、
失败返回，以及未知上游结构不修改文件。三仓库均通过；未据此声称实机安装验收。

样本来源：OpenWrt 25.12.5 基础包中的 LuCI `luci-app-package-manager`，
上游路径为 `applications/luci-app-package-manager/root/usr/libexec/package-manager-call`，
包声明的许可证为 Apache-2.0。样本仅用于回归，正式镜像修改其实际安装的官方脚本。
