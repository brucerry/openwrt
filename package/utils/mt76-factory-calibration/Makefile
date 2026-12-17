include $(TOPDIR)/rules.mk

PKG_NAME:=mt76-factory-calibration
PKG_RELEASE:=3
PKG_SOURCE_VERSION:=092420a2ebecb7ba4302544c36c119c586a61854
PKG_SOURCE:=softmac_mt76-$(PKG_SOURCE_VERSION).tar.gz
PKG_SOURCE_URL:=https://codeload.github.com/mediatek/softmac_mt76/tar.gz
PKG_SOURCE_URL_FILE:=$(PKG_SOURCE_VERSION)
PKG_HASH:=5118b64c869d30763038cd14b430b0b7e1c86c6e7c74a6d923050d9f77111180
PKG_BUILD_DIR:=$(BUILD_DIR)/softmac_mt76-$(PKG_SOURCE_VERSION)
PKG_LICENSE:=GPL-2.0-only
PKGARCH:=all
PKG_FILE_DEPENDS:=./files

include $(INCLUDE_DIR)/package.mk

define Package/mt76-factory-calibration
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=MediaTek mt76 factory Wi-Fi calibration
  DEPENDS:=@TARGET_mediatek_filogic +kmod-mt7915e +mt76-test +iw +mtd +flock \
	+@PACKAGE_CFG80211_TESTMODE +@PACKAGE_MAC80211_DEBUGFS +@KERNEL_DEBUG_FS
endef

define Build/Compile
endef

define Package/mt76-factory-calibration/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) ./files/mt76-calibrate $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/iwpriv $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/ated $(1)/usr/sbin/
	$(INSTALL_DIR) $(1)/lib/firmware/mediatek/mt76-factory
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/firmware/mt7986_wm_mt7975.bin \
		$(PKG_BUILD_DIR)/firmware/mt7986_rom_patch_mt7975.bin \
		$(PKG_BUILD_DIR)/firmware/mt7986_wm.bin \
		$(PKG_BUILD_DIR)/firmware/mt7986_rom_patch.bin \
		$(PKG_BUILD_DIR)/firmware/mt7986_wa.bin \
		$(PKG_BUILD_DIR)/firmware/LICENSE $(1)/lib/firmware/mediatek/mt76-factory/
endef

$(eval $(call BuildPackage,mt76-factory-calibration))
