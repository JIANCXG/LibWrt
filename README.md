# 京东云亚瑟 RE-SS-01 · LibWrt 纯有线版

[查看构建](https://github.com/JIANCXG/LibWrt/actions/workflows/arthur.yml) · [下载固件](https://github.com/JIANCXG/LibWrt/releases) · [专用配置](arthur/wired.config) · [上游说明](https://github.com/LiBwrt/LibWrt/tree/25.12-nss)

**只适用于京东云亚瑟 AX1800 Pro（RE-SS-01）。请认准标签前缀 `arthur-wired-`。** 旧版 `arthur-51405506783-1` 含无线功能。刷写后请用网线连接 LAN 口管理，设备不会提供无线接入、中继、Mesh 或 WPS。

## 有线功能

- 目标平台为 `qualcommax/ipq60xx`，默认网络为 1 个 WAN 和 3 个 LAN。
- 保留 LuCI、NSS 数据通路、ECM、PPPoE、VLAN 和硬件复位键。实际加速效果需要真机验证。
- 设备树禁用 Wi-Fi 和 WCSS，删除 WLAN 卸载属性和 WPS 按键。构建排除 ath11k、无线固件、板级校准包、mac80211、cfg80211、wpad 和无线配置脚本。
- 当前 NSS 源中的 Match 和 Netlink 会强制开启无线卸载，因此与 Wi-Fi Mesh 管理模块一并去掉。依赖相应 Netlink 接口的管理工具可能无法使用。
- NSS 11.4 的 GRE 和 Mirror 模块依赖无线卸载符号，纯有线版禁用这两个模块以及依赖 GRE 的 EoGRE 模块。
- 仓库保留上游其他机型的源文件，自动构建仅选择 RE-SS-01。

## 预装应用

固件预装 OpenClash Neo 0.48.2.6 所需的 27 项依赖，应用本体需另行安装。编译时会核对展开后的配置和发布清单。安装时请将 ARM64 版 APK 上传到路由器的 `/tmp`。该版本的 APK 未签名。请先与下载页的 SHA-256 清单核对，确认来源可信后执行以下命令。

```sh
apk add --allow-untrusted /tmp/openclash-neo-0.48.2.6-arm64.apk
```

| 应用 | 配置 |
| --- | --- |
| PassWall | 使用 Xray 核心，预装 GeoIP、GeoSite 和 GeoView，未预设节点或订阅，不附带 Sing-Box、SmartDNS 和额外代理服务端 |
| Samba4 | 支持通过 LuCI 配置局域网文件共享，默认按共享配置启动。共享 USB 存储前请确认挂载路径和访问权限 |
| Argon | 可在 LuCI 中选择的管理界面主题 |
| UPnP | 使用 miniupnpd 的 nftables 后端，按需开启 |
| iStore | 固定 LinkEase 软件源版本，使用 APK 兼容组件。商店内容依赖在线服务 |
| 定时重启 | 使用 luci-app-autoreboot，按需设置执行时间 |

纯净安装时 PassWall、UPnP 和定时重启默认关闭。保留旧配置升级时请核对已有设置。各版本的完整软件包列表见发布附件 `*.manifest`。

[有线 LuCI 处理脚本](arthur/wired_luci.py) 在软件源安装前移除无线页面、信道分析、无线统计和 iwinfo 依赖，保留网络接口、实时流量和系统负载。更新 LuCI 源时需重新检查此脚本。在线替换 LuCI 核心包可能恢复上游无线依赖。

专用配置保留内核 QCA807X PHY、QCA SSDK 和 NSS 数据通路，通过亚瑟专用内核配置停用 WCSS 加载器及 QCA808X，排除 Aquantia、QCA83xx、QCA8K DSA 及 DSA 核心模块。保留 USB 存储。

## 网络与内存

**网口调度**　亚瑟的 WAN 和三个 LAN 由 ECM 和系统网络服务统一管理 Linux 收包调度。启动末尾的 `set-irq-affinity` 只设置这四个端口的发包队列（XPS），保留 NSS 自身的收包策略和硬件中断设置。

**文件共享**　使用默认模板时，未配置共享的设备不常驻运行 `smbd` 和 `nmbd`。在 LuCI 中添加首个带名称和路径的共享并保存应用后，Samba4 自动启动。删除最后一个共享并应用后，服务退出。已有共享、自定义 `smb.conf` 或模板、域服务和 Winbind 仍沿用原启动方式。如需无共享时也保持运行，可通过 SSH 执行以下命令。将 `1` 改为 `0` 并重新执行即可恢复按需模式。

```sh
uci set 'samba4.@samba[0].always_on=1'
uci commit samba4
reload_config
```

**压缩交换空间**　未指定容量时，ZRAM 默认提供 64 MiB 逻辑交换空间，按实际使用占用内存，不回写 eMMC。保留已有的容量、压缩算法和优先级设置。可在 LuCI 系统设置中调整容量，或执行 `/etc/init.d/zram disable` 并在下次重启时停用。保留 OpenClash Neo 更新订阅所需的 `vm.overcommit_memory=1`。

**真机观察**　运行 `arthur-status` 查看当前队列、内存、ZRAM 和相关进程。运行 `arthur-status 60` 可在前台连续采样 60 次，间隔约一秒。建议在更新订阅和传输共享文件时观察采样期间最低可用内存 `min_available_kib`、ZRAM 实际内存占用 `ram_bytes`，以及 `oom_kill` 计数是否增加。命令只读，不安装后台监控服务。

### Q6 内存优化

第三阶段在亚瑟专用设备树中停用 WCSS 的 55 MiB Q6 预留区，保留 NSS 的 16 MiB 预留和其他内存区域。Factory 和 Sysupgrade 使用同一份内核与设备树。实际可用内存增量和稳定性需真机验证。可将[只读报告脚本](arthur/q6-report.sh)复制到路由器后执行 `sh /tmp/q6-report.sh`，对比升级前后的 `MemTotal` 和运行中的设备树。第二阶段提交 `48d3b122` 保留原内存布局。

## 下载与核对

| 文件 | 用途 |
| --- | --- |
| `*-sysupgrade.bin` | 供兼容的 OpenWrt / LibWrt 系统升级 |
| `*-factory.bin` | 仅供明确支持该镜像格式的对应引导或恢复环境使用 |
| `*.manifest` | 固件内的软件包与版本 |
| `config.buildinfo`、`full.config`、`feeds.buildinfo` | 精简配置、完整配置及软件源提交 |
| `version.txt`、`sha256sums` | 源码提交和文件校验值 |

**内核上限为 6 MiB（6,291,456 字节）。** Factory 镜像中的 rootfs 从 6 MiB 偏移处开始。两种镜像各自的完整文件上限为 **100,000,000 字节**，实际可写入的容量取决于设备的 eMMC 分区。

### 升级前检查

刷写前请备份配置，核对机身型号、引导程序和 eMMC 分区。系统升级只选 `*-sysupgrade.bin`，内核和根文件系统分别写入 `0:HLOS` 和 `rootfs`。不要强制跳过兼容性检查，也不要凭文件名判断原厂后台是否支持直接刷入。保留设置时可能迁移旧无线配置，但无法启用已移除的无线驱动。

下载同一版本的所有附件后，可在 Linux 下运行 `sha256sum -c sha256sums`。Windows 下可用 `Get-FileHash *.bin -Algorithm SHA256` 与校验表逐项比对。

**自动预检由路由器当前运行的系统执行。** 安装含此功能的版本后，后续升级会拒绝 Factory 镜像，检查 Sysupgrade 归档内的 `kernel` 和 `root`，并核对内核上限及两个分区的实际容量。保留配置时，正式写入前还会按生成的备份大小复核空间。`sysupgrade -T` 只做验证，不会自动生成配置备份。

从旧系统首次升级时，请把新版[只读检查脚本](arthur/check-space.sh)和升级镜像放到路由器的 `/tmp`，将下列命令中的文件名换成实际名称。已有配置备份时可将备份文件路径作为第二个参数。

```sh
sh /tmp/check-space.sh /tmp/实际文件名-sysupgrade.bin
```

此脚本不能替代系统的 `fwtool` 兼容性检查。检查通过后仍需为可写层预留空间。

## 构建与维护

[主工作流](.github/workflows/arthur.yml) 在 GitHub Actions 启用后支持手动运行、分支代码推送和每月定时重建（北京时间每月 2 日 03:17）。仅修改 Markdown 或维护工作流时跳过编译。下载目录 `dl` 和编译缓存 `.ccache` 分开保存和复用。

构建前检查展开后的配置。发布前用[检查脚本](arthur/check.py)核对两份镜像的设备标识、内核、根文件系统、软件包和设备树。内核占用达到 6 MiB 上限的 90% 时发出预警，超过上限则停止发布。自动检查不包括真机启动、端口连通性或吞吐量测试。

[软件源锁文件](arthur/feeds.lock) 单独管理，更新源码时应同步检查锁定版本。定时重建使用锁定版本，不会自动引入上游修复。

旧版清理默认关闭。在仓库 Actions 变量中设置 `ARTHUR_PRUNE=true` 后，[维护工作流](.github/workflows/maintenance.yml) 每周一北京时间 02:29 清理旧版，保留最新 5 个由 GitHub Actions 发布的正式纯有线版，删除更早的对应 Release 和附件，保留 Git 标签及其他版本。

## 本地复现

使用非 root Linux 环境，依赖列表见主工作流。本地和 CI 共用[构建准备脚本](arthur/prepare.sh)，用于核对并安装锁定的 feeds、裁剪 LuCI、应用 [Samba4 按需启动修改](arthur/wired_samba.py)、复制内核配置、内存设置和诊断脚本，最后展开并检查固件配置。复现指定版本时，请在进入仓库后先检出对应标签。旧标签缺少准备脚本时，请按该标签的主工作流操作。

```bash
git clone -b 25.12-nss --single-branch https://github.com/JIANCXG/LibWrt.git &&
cd LibWrt &&
python3 -m unittest discover -s arthur/tests &&
bash arthur/prepare.sh &&
make download -j8 && make -j"$(nproc)" &&
python3 arthur/check.py bin/targets/qualcommax/ipq60xx
```

基于 [LiBwrt](https://github.com/LiBwrt/LibWrt)、[OpenWrt](https://openwrt.org/) 和 [ImmortalWrt](https://github.com/immortalwrt)。感谢 JiaY-shi、qosmio、laipeng668 及上游贡献者。许可证见 [COPYING](COPYING)。
