# SPDX-License-Identifier: GPL-2.0-only
ifneq ($(filter y,$(CONFIG_TARGET_qualcommax_ipq60xx_DEVICE_jdcloud_re-ss-01) \
	$(CONFIG_TARGET_DEVICE_qualcommax_ipq60xx_DEVICE_jdcloud_re-ss-01)),)
PKG_FILE_DEPENDS += $(TOPDIR)/arthur/check-space.sh
define Package/base-files/install-target
	$(INSTALL_BIN) $(TOPDIR)/arthur/check-space.sh $(1)/lib/upgrade/arthur-check
	$(call Package/base-files/arthur-wired,$(1))
endef
endif

ifeq ($(CONFIG_TARGET_qualcommax_ipq60xx_DEVICE_jdcloud_re-ss-01),y)
define Package/base-files/arthur-wired
	rm -f $(1)/etc/hotplug.d/firmware/11-ath11k-caldata \
		$(1)/etc/hotplug.d/ieee80211/11_fix_wifi_mac \
		$(1)/etc/rc.button/rfkill
endef
endif
