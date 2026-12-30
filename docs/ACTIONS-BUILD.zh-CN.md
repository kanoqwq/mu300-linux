# 在 GitHub Actions 构建 MU300 固件

1. Fork 仓库后，在 **Actions** 页面启用工作流。
2. 打开 **Build firmware ZIP → Run workflow**，选择 `mu300-7.2`、`mu300-6.18` 或 `all`。
3. 构建成功后，在本次运行的 **Artifacts** 下载 ZIP、SHA-256 校验文件和构建记录。
   解开外层 Artifact 后可用 `sha256sum -c *.zip.sha256` 校验固件 ZIP。

每条内核线生成一份通用包，包含 F50、V50 和 U30 Air（M3）的安装支持。
GitHub 托管 runner 编译固件并组包。安装所需的设备专属 Android 运行文件由安装器从目标设备读取。
从较早版本差分升级到这类通用固件时，请用同期新版 Diff Studio 生成差分，保留设备上已提取的 Android 运行文件。
工作流随仓库版本选择匹配的公共安装器归档。若维护分支改动了安装器子模块，
该提交对应的三个安装器归档也需要在共享安装器仓库发布。

已有本机构建环境仍可通过 **Build firmware ZIP from prepared local workspace**
使用自托管 runner，或直接按[本地构建规范](LOCAL-BUILD.zh-CN.md)运行打包。
