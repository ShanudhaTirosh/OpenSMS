from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonIcon, MDButtonText
from kivymd.uix.scrollview import MDScrollView

from kivy.lang import Builder
import ui.kv  # noqa: F401  (KV globals SP_*, R_*, TOUCH)
from ui.tokens import LIGHT
from screens.components import MetricTile, StatusBadge  # noqa: F401 (registers the KV rules)
from kivy.uix.widget import Widget
from kivy.properties import StringProperty, NumericProperty, ObjectProperty, ColorProperty, BooleanProperty
from kivy.metrics import dp, sp
from kivy.utils import platform

Builder.load_string('''
<ButtonControl>
    pos_hint: {"center_x": .5}
    theme_bg_color: "Custom"
    md_bg_color: root.btn_colour
    size_hint_y: None
    height: dp(56)
    radius: [dp(28)]
    MDButtonIcon:
        icon: root.btn_icon
        theme_icon_color: "Custom"
        icon_color: "white"
    MDButtonText:
        text: root.btn_txt
        theme_text_color: "Custom"
        text_color: "white"
        font_style: "Title"
        role: "medium"

<AppHomeBox>:
    orientation: 'vertical'
    spacing: SP_SM

    MDScrollView:
        do_scroll_x: False
        size_hint_y: 1

        MDBoxLayout:
            orientation: 'vertical'
            adaptive_height: True
            spacing: SP_LG
            padding: SP_SM, SP_XS, SP_SM, SP_LG

            # Update Available Banner (Visible when GitHub release detected); wraps on narrow screens / large fonts
            StatusBadge:
                id: update_banner_btn
                opacity: 1 if root.has_update else 0
                disabled: not root.has_update
                height: max(self.minimum_height, TOUCH) if root.has_update else 0
                text: root.update_banner_text
                icon: "cloud-download"
                tone_color: app.ui.info
                bg_color: app.ui.info_bg
                on_release: app.open_update_dialog_from_banner()

            # Gateway Hero Status Card
            MDBoxLayout:
                orientation: 'vertical'
                adaptive_height: True
                radius: [R_LG]
                padding: SP_LG
                spacing: SP_MD
                theme_bg_color: "Custom"
                md_bg_color: app.ui.header

                # Status Header Row
                MDBoxLayout:
                    orientation: 'horizontal'
                    adaptive_height: True
                    spacing: SP_MD

                    MDButtonIcon:
                        id: status_icon
                        icon: "check-circle" if root.is_online else "cellphone-wireless"
                        theme_icon_color: "Custom"
                        icon_color: app.ui.success if root.is_online else app.ui.warning
                        pos_hint: {"center_y": 0.5}

                    MDBoxLayout:
                        orientation: 'vertical'
                        adaptive_height: True
                        spacing: SP_XS

                        MDLabel:
                            id: api_srv_lbl
                            text: "GATEWAY ONLINE" if root.is_online else "GATEWAY STANDBY"
                            font_style: "Title"
                            role: "medium"
                            adaptive_height: True

                        MDLabel:
                            id: api_port_sublbl
                            text: "Listening on Port 9292 • Ready" if root.is_online else "Port 9292 • Tap Start Server below"
                            font_style: "Label"
                            role: "medium"
                            theme_text_color: "Secondary"
                            adaptive_height: True

                # Primary Action Button (Start / Stop) positioned prominently in Hero Card
                ButtonControl:
                    id: api_srv_btn
                    style: "filled"
                    size_hint_x: 1
                    pos_hint: {"center_x": .5}
                    on_release: app.api_server_mgr(self)

                MDDivider:
                    size_hint_x: 1

                # Network Addresses Section
                MDBoxLayout:
                    orientation: 'vertical'
                    adaptive_height: True
                    spacing: SP_SM

                    # Tailscale Mesh Indicator Badge (Tap to view Mesh setup)
                    StatusBadge:
                        id: ts_chip_lbl
                        text: "Tailscale Mesh: Connected" if root.has_tailscale else "Tailscale: Not detected (Tap to setup)"
                        icon: "shield-check" if root.has_tailscale else "shield-off"
                        tone_color: app.ui.success if root.has_tailscale else app.ui.error
                        bg_color: app.ui.success_bg if root.has_tailscale else app.ui.error_bg
                        on_release: app.goto_tailscale_screen()

                    MDLabel:
                        text: "Active Network Addresses (Wi-Fi / VPN / LAN):"
                        font_style: "Label"
                        role: "small"
                        theme_text_color: "Secondary"
                        adaptive_height: True

                    MDLabel:
                        id: ip_addresses_lbl
                        text: "Discovering network addresses..."
                        font_style: "Body"
                        role: "medium"
                        adaptive_height: True

                    MDLabel:
                        id: api_endpoint_lbl
                        text: "Endpoint: http://127.0.0.1:9292/sms/"
                        font_style: "Label"
                        role: "medium"
                        theme_text_color: "Primary"
                        adaptive_height: True

                # Quick Copy Action Row
                MDGridLayout:
                    cols: 2 if root.width >= dp(360) * FS else 1
                    adaptive_height: True
                    spacing: SP_SM
                    size_hint_x: 1

                    MDButton:
                        style: "outlined"
                        size_hint_x: 0.5
                        height: TOUCH
                        on_release: app.copy_endpoint_url()
                        MDButtonIcon:
                            icon: "content-copy"
                        MDButtonText:
                            text: "Copy URL"

                    MDButton:
                        style: "outlined"
                        size_hint_x: 0.5
                        height: TOUCH
                        on_release: app.copy_curl_example()
                        MDButtonIcon:
                            icon: "code-tags"
                        MDButtonText:
                            text: "Copy cURL"

            # Live Metrics Dashlet Row
            MDBoxLayout:
                orientation: 'horizontal'
                adaptive_height: True
                spacing: SP_SM

                MetricTile:
                    id: metric_sent_today
                    label: "Sent Today"
                    value: root.metric_sent_today
                    tone: "success"

                MetricTile:
                    id: metric_success_rate
                    label: "Success Rate"
                    value: root.metric_success_rate
                    tone: "info"

                MetricTile:
                    id: metric_queue
                    label: "Queue Depth"
                    value: root.metric_queue
                    tone: "warning"

            # Quick Operations & Tools Card
            MDBoxLayout:
                orientation: 'vertical'
                adaptive_height: True
                radius: [R_LG]
                padding: SP_LG
                spacing: SP_MD
                theme_bg_color: "Custom"
                md_bg_color: app.ui.card

                MDLabel:
                    text: "Quick Operations"
                    font_style: "Title"
                    role: "small"
                    adaptive_height: True

                MDGridLayout:
                    cols: 2 if root.width >= dp(400) * FS else 1   # two ~160 dp buttons + gaps need about 390 dp
                    adaptive_height: True
                    spacing: SP_SM
                    size_hint_x: 1

                    MDButton:
                        style: "tonal"
                        size_hint_x: 0.5
                        height: TOUCH
                        on_release: app.show_test_sms_dialog()
                        MDButtonIcon:
                            icon: "send"
                        MDButtonText:
                            text: "Send Test SMS"

                    MDButton:
                        style: "tonal"
                        size_hint_x: 0.5
                        height: TOUCH
                        on_release: app.show_quick_connect_dialog()
                        MDButtonIcon:
                            icon: "link-variant"
                        MDButtonText:
                            text: "Quick Connect"

                    MDButton:
                        style: "tonal"
                        size_hint_x: 0.5
                        height: TOUCH
                        on_release: app.goto_tailscale_screen()
                        MDButtonIcon:
                            icon: "shield-account-outline"
                        MDButtonText:
                            text: "Remote Mesh"

                    MDButton:
                        style: "tonal"
                        size_hint_x: 0.5
                        height: TOUCH
                        on_release: app.check_for_updates_manually()
                        MDButtonIcon:
                            icon: "cloud-search-outline"
                        MDButtonText:
                            text: "Check Updates"

            Widget:
                size_hint_y: None
                height: SP_MD
''')

class AppHomeBox(MDBoxLayout):
    is_online = BooleanProperty(False)
    has_tailscale = BooleanProperty(False)
    has_update = BooleanProperty(False)
    update_banner_text = StringProperty("⚡ Update Available • Tap to Install")
    metric_sent_today = StringProperty("0")
    metric_success_rate = StringProperty("100%")
    metric_queue = StringProperty("0")

class ButtonControl(MDButton):
    btn_icon = StringProperty("play")
    btn_txt = StringProperty("Start Server")
    btn_colour = ColorProperty(list(LIGHT.go))
