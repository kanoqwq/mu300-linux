# 在 GitHub Actions 打正式固件包

工作流 **Build firmware ZIP** 调用本地的 `tools/build-release.py check` 和
`tools/build-release.py package`，使用相同的来源、机型和完整安装包校验。
构建完成后从该次运行的 **Artifacts** 下载 ZIP、SHA-256 文件和 `BUILD-RUN.json`。
包也会留在 runner 检出的 `release/` 中。

## 首次设置

1. Fork 仓库后，在 **Actions** 启用工作流。默认维护分支是 `minikano-openwrt-feats`。
2. 在已能本地出包的 Linux 主机或 WSL2 中配置自托管 runner，并添加
   `openwrt-build` 标签。推荐专用 runner，只在自己的可信 fork 中启用。
   runner 用户需要能使用 Docker，正式组包需要通过 `sudo -n` 运行。
3. 在 **Settings → Secrets and variables → Actions → Variables** 中填写路径。
   路径都以 runner 内部看到的 Linux 绝对路径为准。

| 变量 | 用途 |
| --- | --- |
| `OPENWRT_BUILD_REPO` | runner 上准备好的这个仓库检出，含递归初始化的子模块 |
| `OPENWRT_BUILD_WORKSPACE` | 现有编译缓存和组包工作区 |
| `OPENWRT_BUILD_LAYOUT` | 本机输入登记 JSON。省略时读取该检出中的 `tools/build-layout.json` |
| `OPENWRT_GUI_ARTIFACT` | 可选的 Windows 安装器产物目录 |
| `OPENWRT_GUI_MACOS_ARTIFACT` | 可选的 Apple Silicon 安装器产物目录 |
| `OPENWRT_GUI_ANDROID_ARTIFACT` | 可选的 Android 安装器产物目录 |

准备已登记的 Android 派生文件、boot/misc 模板、维护工具、匹配的内核模块和补丁 APK。独立检出建议用自有 `--config` 明确登记 `inputs` 和 `desktop_tools`，本仓库默认路径引用的是维护机目录。三平台安装器可用下表变量显式指定已有的匹配产物。
具体登记方法见 [本地构建规范](LOCAL-BUILD.zh-CN.md)。构建输入保留在 runner，
Actions 只取当前任务已校验的最终产物。GitHub 托管 runner 没有这里需要的已准备输入。

## 出包

确保本机检出是干净的，并与 GitHub 上本次选择的提交一致。若修改过内核或其他
编译输入，先用本地构建规范里的对应命令更新它们，再启动组包。工作流不会切换本机检出。

进 **Actions → Build firmware ZIP → Run workflow**，选择
`mu300-7.2`、`mu300-6.18` 或 `all`。每条内核线生成一份通用固件，支持本仓库原有机型。
工作流只存入 Artifacts，下载后可用 `sha256sum -c *.zip.sha256` 复核。
失败时保留本机 `out/build-logs/` 和已有的构建现场。

**Mainline kernel build** 仍是内核回归。请将 fork 的默认分支设为 `minikano-openwrt-feats`，或把 `firmware-zip.yml` 纳入 fork 的默认分支，GitHub 才会提供手动运行入口。
