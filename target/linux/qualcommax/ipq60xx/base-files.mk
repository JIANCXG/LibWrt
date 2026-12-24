# SPDX-License-Identifier: GPL-2.0-only
ifeq ($(CONFIG_TARGET_qualcommax_ipq60xx_DEVICE_jdcloud_re-ss-01),y)
define Package/base-files/install-target
	rm -f $(1)/etc/hotplug.d/firmware/11-ath11k-caldata \
		$(1)/etc/hotplug.d/ieee80211/11_fix_wifi_mac
endef
endif
