# 快应用动画补全 StarGlide

为小米手环上的快应用补全打开和退出动画的 [Canopus](https://github.com/AstralSightStudios/Canopus) 模块。

## 0.1.0 支持范围

仅适用于下表列出的国行固件。请按机型选择安装包，各版本不能混用。

| 机型 | 固件 | 安装包与测试状态 |
| --- | --- | --- |
| 小米手环 10 Pro | 3.101.043 | [下载](https://github.com/taskschd1145/StarGlide/releases/download/v0.1.0/StarGlide-0.1.0-band10pro-3.101.043.canopus) · 支持 |
| 小米手环 10 标准版 / NFC | 3.1.33 | [下载](https://github.com/taskschd1145/StarGlide/releases/download/v0.1.0/StarGlide-0.1.0-band10-3.1.33.canopus) · 实验性支持，未经真机测试 |
| 小米手环 11 标准版 / NFC | 4.100.179 | [下载](https://github.com/taskschd1145/StarGlide/releases/download/v0.1.0/StarGlide-0.1.0-band11-4.100.179.canopus) · 实验性支持，未经真机测试，不适用于 4.100.211 |
| 小米手环 9 Pro | 3.1.190 | [实验包](https://github.com/taskschd1145/StarGlide/releases/download/v0.1.0/StarGlide-0.1.0-band9pro-3.1.190-experimental.canopus) · 已知启用失败，暂不建议安装 |

### 9 Pro 已知问题

0.1.0 在部分设备上激活失败，系统错误为 -20，模块错误显示为 -16。StarGlide 在服务表指针与预期不符时会返回 -16。仅凭这个数字无法确定是注册表故障或其他模块冲突。

### 0.1.1 开发版

感谢社区用户提供 9 Pro 修复源码和测试用例。四款机型现在都可以在符合检查条件的现有服务表上启用，停用时仅在仍持有入口的情况下恢复原表。10 Pro 的导航入口如果已被改动，仍会拒绝激活。

上表下载链接仍指向 0.1.0。0.1.1 尚未完成真机验证。地址范围检查只过滤明显无效地址，不能证明目标地址实际映射或回调可执行，也不能保证前一个模块始终驻留。

## 本地构建
Linux 或 WSL，安装 Git、GitHub CLI、Python 3.11+、Rust/Cargo、Clang 19 和 LLD 19，确认 clang 和 ld.lld 在 PATH 中。首次构建需要联网下载 SDK 和依赖。在项目根目录运行

    bash build.sh band9pro

可换为其他目录名。测试还需在 Python 环境安装 requirements.txt 中的依赖，并提供对应固件的原始 AP 镜像。

    bash build.sh band9pro /path/to/vela_ap.bin

没有 AP 镜像时，可以使用 Clang、LLD 和上述 Python 依赖运行四个机型的服务表测试。测试使用模拟的 SDK 声明和合成数据，直接执行 ARM 版安装与恢复逻辑，不验证 SDK 打包、固件指纹或实际动画。

    python tests/dispatch.py

仿真不包含真实设备的注册表持久化和画面绘制。安装前确认能停用模块并恢复。SDK 和固件未打包。

## 许可证

StarGlide 采用 [Apache License 2.0](LICENSE)。仓库不包含固件或 Canopus SDK 源码。Canopus 本身采用 AGPL-3.0-only，模块分发适用其[模块豁免](https://github.com/AstralSightStudios/Canopus/blob/48c426859c24e465af04bd35f2fe02ab97d69c29/README.md#模块豁免)。
