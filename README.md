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

固件预装 OpenClash Neo 0.48.2.6 所需的 27 项依赖。编译时会核对展开后的配置和发布清单。安装时请将 ARM64 版 APK 上传到路由器的 `/tmp`。该版本的 APK 未签名。请先与下载页的 SHA-256 清单核对，确认来源可信后执行以下命令。

```sh
apk add --allow-untrusted /tmp/openclash-neo-0.48.2.6-arm64.apk
```

| 应用 | 配置 |
| --- | --- |
| PassWall | 使用 Xray 核心，预装 GeoIP、GeoSite 和 GeoView，未预设节点或订阅，不附带 Sing-Box、SmartDNS 和额外代理服务端 |
| AdGuard Home | 包含核心及管理页面。启用前请规划 DNS 监听端口，避免与 dnsmasq 或 PassWall 冲突 |
| UPnP | 使用 miniupnpd 的 nftables 后端，按需开启 |
| iStore | 固定 LinkEase 软件源版本，使用 APK 兼容组件。商店内容依赖在线服务 |
| 定时重启 | 使用 luci-app-autoreboot，按需设置执行时间 |

另附命令行工具 `htop` 和 `iperf3`，不自动启动测速服务。

纯净安装时 PassWall、AdGuard Home、UPnP 和定时重启沿用上游关闭状态。保留旧配置升级时请核对已有设置。

[有线 LuCI 处理脚本](arthur/wired_luci.py) 在软件源安装前移除无线页面、信道分析、无线统计和 iwinfo 依赖，保留网络接口、实时流量和系统负载。更新 LuCI 源时需重新检查此脚本。在线替换 LuCI 核心包可能恢复上游无线依赖。

专用配置保留内核 QCA807X PHY、QCA SSDK 和 NSS 数据通路，通过亚瑟专用内核配置停用 WCSS 加载器及 QCA808X，排除 Aquantia、QCA83xx、QCA8K DSA 及 DSA 核心模块。保留 USB 存储。

## 下载与核对

| 文件 | 用途 |
| --- | --- |
| `*-sysupgrade.bin` | 供兼容的 OpenWrt / LibWrt 系统升级 |
| `*-factory.bin` | 仅供明确支持该镜像格式的对应引导或恢复环境使用 |
| `*.manifest` | 固件内的软件包与版本 |
| `config.buildinfo`、`full.config`、`feeds.buildinfo` | 精简配置、完整配置及软件源提交 |
| `version.txt`、`sha256sums` | 源码提交和文件校验值 |

**内核上限为 6 MiB（6,291,456 字节）。** Factory 镜像中的 rootfs 从 6 MiB 偏移处开始。Sysupgrade 分开写入内核和 rootfs，升级前请核对设备的 `0:HLOS` 和 `rootfs` 实际容量。

两种镜像按完整文件分别检查，每份不超过 **100,000,000 字节**。这不是分区容量。可在设备上使用同版本的[只读检查脚本](arthur/check-space.sh)，运行 `sh check-space.sh /tmp/实际文件名-sysupgrade.bin`，核对当前 eMMC 分区和镜像大小。另需为备份和可写层预留空间。

刷写前备份配置，核对机身型号、引导程序和 eMMC 分区。升级脚本使用 `0:HLOS` 和 `rootfs`。不要强制跳过兼容性检查，也不要凭文件名判断原厂后台是否支持直接刷入。旧无线配置可能随保留设置迁移，但无法启用已移除的无线驱动。

下载同一版本的所有附件后，可在 Linux 下运行 `sha256sum -c sha256sums`。Windows 下可用 `Get-FileHash *.bin -Algorithm SHA256` 与校验表逐项比对。

## 构建与维护

[主工作流](.github/workflows/arthur.yml) 在 GitHub Actions 启用后支持手动运行、分支代码推送和每月定时重建（北京时间每月 2 日 03:17）。仅修改 Markdown 或维护工作流时跳过编译。下载目录与编译缓存可跨构建复用。

构建前检查展开后的配置。发布前用[检查脚本](arthur/check.py)核对两份镜像的设备标识、内核、根文件系统、软件包和设备树。自动检查不包括真机启动、端口连通性或吞吐量测试。

[维护工作流](.github/workflows/maintenance.yml) 每周一北京时间 02:29 同步上游到独立的 `upstream/25.12-nss` 分支，供审查后合并。不会自动改写主分支。[软件源锁文件](arthur/feeds.lock) 单独管理，更新源码时应同步检查锁定版本。定时重建使用锁定版本，不会自动引入上游修复。

旧版清理默认关闭。在仓库 Actions 变量中设置 `ARTHUR_PRUNE=true` 后，维护流程保留最新 5 个由 GitHub Actions 发布的正式纯有线版，删除更早的对应 Release 和附件，保留 Git 标签及其他版本。

## 本地复现

使用非 root Linux 环境，依赖列表见主工作流。要复现具体版本，请在更新 feeds 前检出该版本的标签。

```bash
git clone -b 25.12-nss --single-branch https://github.com/JIANCXG/LibWrt.git
cd LibWrt
cp arthur/feeds.lock feeds.conf
./scripts/feeds update -a
python3 arthur/wired_luci.py
./scripts/feeds update -i luci
./scripts/feeds install -p istore luci-app-store && ./scripts/feeds install -a
install -Dm644 arthur/kernel.config env/kernel-config
cp arthur/wired.config .config
make defconfig && python3 arthur/check.py
make download -j8 && make -j"$(nproc)"
python3 arthur/check.py bin/targets/qualcommax/ipq60xx
```

基于 [LiBwrt](https://github.com/LiBwrt/LibWrt)、[OpenWrt](https://openwrt.org/) 和 [ImmortalWrt](https://github.com/immortalwrt)。感谢 JiaY-shi、qosmio、laipeng668 及上游贡献者。许可证见 [COPYING](COPYING)。
