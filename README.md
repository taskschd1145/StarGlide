# 快应用动画补全 StarGlide

为小米手环上的快应用补全打开和退出动画的 [Canopus](https://github.com/AstralSightStudios/Canopus) 模块。

## 0.1.1 支持范围

仅适用于表中列出的国行固件。请按机型和固件选择安装包，各版本不能混用。

| 机型 | 固件 | 支持状态 |
| --- | --- | --- |
| 小米手环 10 Pro | 3.101.043 | 支持 |
| 小米手环 10 标准版 / NFC | 3.1.33 | 实验性支持，未经真机测试 |
| 小米手环 11 标准版 / NFC | 4.100.179 | 实验性支持，未经真机测试，不适用于 4.100.211 |
| 小米手环 9 Pro | 3.1.190 | 0.1.1 安装包仍可能激活失败，暂勿使用 |

### 下载 0.1.1

从 [GitHub Release](https://github.com/taskschd1145/StarGlide/releases/tag/v0.1.1) 下载对应机型的 `.canopus` 安装包。0.1.1 通过 Linux CI 使用项目锁定的 Canopus SDK 构建，并通过包校验。所有机型仍需真机验证。

0.1.0 和 0.1.1 的 9 Pro 版本均报告激活失败。新的修复 PR 为现有服务表地址范围补充了回归测试，修正版仍使用 0.1.1 版本号，真机验证前请勿安装当前 Release 中的 9 Pro 包。

## 本地构建

需要 Linux 或 WSL、Git、GitHub CLI、Python 3.11+、Rust/Cargo、Clang 和 LLD，并确保 `clang`、`ld.lld` 在 PATH 中。首次构建需要联网下载 SDK 和依赖。在项目根目录运行：

    bash build.sh band9pro

机型参数可用 `band10`、`band10pro`、`band11`。测试还需安装 `requirements.txt` 中的 Python 依赖，并提供对应固件的原始 AP 镜像：

    bash build.sh band9pro /path/to/vela_ap.bin

没有 AP 镜像时，可运行服务表 ARM 模拟测试：

    python tests/dispatch.py

模拟测试不验证实际固件地址映射、完整打包或真机画面表现。SDK 和固件未包含在仓库中。

## 许可证

StarGlide 采用 [Apache License 2.0](LICENSE)。仓库不包含固件或 Canopus SDK 源码。Canopus 本身采用 AGPL-3.0-only，模块分发适用其[模块豁免](https://github.com/AstralSightStudios/Canopus/blob/48c426859c24e465af04bd35f2fe02ab97d69c29/README.md#模块豁免)。
