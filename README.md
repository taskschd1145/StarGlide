# 快应用动画补全 StarGlide

为小米手环上的快应用补全打开和退出动画的 [Canopus](https://github.com/AstralSightStudios/Canopus) 模块。

## 支持范围与下载

仅适用于表中列出的国行固件。请按机型和固件选择对应版本。请按机型和固件选择安装包，各版本不能混用。

| 机型 | 固件 | 支持状态 | 下载 |
| --- | --- | --- | --- |
| 小米手环 10 Pro | 3.101.043 | 支持 | [0.1.1](https://github.com/taskschd1145/StarGlide/releases/tag/v0.1.1) |
| 小米手环 10 标准版 / NFC | 3.1.33 | 0.1.2 表盘入口修正版，仍需真机测试 | [0.1.1](https://github.com/taskschd1145/StarGlide/releases/tag/v0.1.1) |
| 小米手环 11 标准版 / NFC | 4.100.179 | 0.1.2 表盘入口修正版，仍需真机测试，不适用于 4.100.211 | [0.1.1](https://github.com/taskschd1145/StarGlide/releases/tag/v0.1.1) |
| 小米手环 9 Pro | 3.1.190 | 表盘入口修正版，待真机验证 | [0.1.2](https://github.com/taskschd1145/StarGlide/releases/tag/v0.1.2) |

### 小米手环 9 Pro · 0.1.2

针对启用模块后只能从应用列表打开 Canopus 管理器、表盘入口提示 `result=6 error=0` 的问题，0.1.2 保留管理器的活动表地址，通过 Canopus 的指针回调接口接入动画。该修改仅适用于 9 Pro 国行 3.1.190。

更新后按管理器提示重启。请分别从表盘和应用列表打开管理器，并检查快应用打开、退出及停用模块后的表现。其他机型继续使用 0.1.1。

### 小米手环 10 / 11 · 0.1.2`n`n0.1.2 保留 Canopus 管理器检查的活动服务表地址，通过指针回调接入动画。安装后请按管理器提示重启，分别从表盘和应用列表打开管理器。该版本已通过本地构建、包校验和共享回归测试，仍需对应手环真机验证。`n`n## 本地构建

需要 Linux 或 WSL、Git、GitHub CLI、Python 3.11+、Rust/Cargo、Clang 和 LLD，并确保 `clang`、`ld.lld` 在 PATH 中。首次构建需要联网下载 SDK 和依赖。在项目根目录运行：

    bash build.sh band9pro

机型参数可用 `band10`、`band10pro`、`band11`。测试还需安装 `requirements.txt` 中的 Python 依赖，并提供对应固件的原始 AP 镜像：

    bash build.sh band9pro /path/to/vela_ap.bin

没有 AP 镜像时，可运行服务表 ARM 模拟测试：

    python tests/dispatch.py

构建 9 Pro 后，可用已下载的 Canopus SDK 运行管理器入口回归测试。

    python band9pro/tests/manager.py

模拟测试不验证实际固件地址映射、完整打包或真机画面表现。SDK 和固件未包含在仓库中。

## 许可证

StarGlide 采用 [Apache License 2.0](LICENSE)。仓库不包含固件或 Canopus SDK 源码。Canopus 本身采用 AGPL-3.0-only，模块分发适用其[模块豁免](https://github.com/AstralSightStudios/Canopus/blob/48c426859c24e465af04bd35f2fe02ab97d69c29/README.md#模块豁免)。

