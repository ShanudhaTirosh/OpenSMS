from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.button import MDButton, MDButtonIcon, MDButtonText
from kivymd.uix.textfield import MDTextField

from kivy.lang import Builder
from kivy.uix.widget import Widget
from kivy.properties import StringProperty, NumericProperty, ObjectProperty, ColorProperty, BooleanProperty
from kivy.metrics import dp, sp
from kivy.utils import platform

Builder.load_string('''

<ApiKeyTxtbox>:
    mode: "outlined"
    readonly: True

<SettingsBox>:
    orientation: "vertical"
    spacing: dp(8)

    # Top Action Buttons
    MDBoxLayout:
        # side by side while they fit, stacked on narrow screens / large fonts
        orientation: "horizontal" if root.width >= dp(340) * FS else "vertical"
        adaptive_height: True
        adaptive_width: True
        spacing: SP_MD
        pos_hint: {"center_x": .5}
        padding: SP_SM, SP_XS

        MDButton:
            size_hint_y: None
            height: TOUCH
            theme_bg_color: "Custom"
            md_bg_color: app.ui.go
            on_release: app.save_settings(self)
            MDButtonIcon:
                icon: "content-save"
                color: "white"
            MDButtonText:
                text: "Save Settings"
                color: "white"

        MDButton:
            size_hint_y: None
            height: TOUCH
            theme_bg_color: "Custom"
            md_bg_color: app.ui.neutral_solid
            on_release: app.confirm_reset_settings()
            MDButtonIcon:
                icon: "restore"
                color: "white"
            MDButtonText:
                text: "Reset"
                color: "white"

    MDScrollView:
        do_scroll_x: False

        MDBoxLayout:
            id: main_scroll_bx
            orientation: "vertical"
            adaptive_height: True
            spacing: dp(10)
            padding: dp(8), dp(4), dp(8), dp(16)

            # System & App Updates Card
            MDBoxLayout:
                orientation: "vertical"
                adaptive_height: True
                radius: [dp(14)]
                padding: dp(14)
                spacing: dp(8)
                theme_bg_color: "Custom"
                md_bg_color: app.ui.card_raised

                MDLabel:
                    text: "Application & Updates"
                    font_style: "Title"
                    role: "small"
                    adaptive_height: True

                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "update"
                    MDListItemHeadlineText:
                        text: "Auto-Check for Updates"
                    MDListItemSupportingText:
                        text: "Check GitHub Releases on app startup"
                    MDSwitch:
                        id: auto_update_sw
                        pos_hint: {"center_y": 0.5}
                        icon_active: "check"
                        icon_inactive: "close"
                        icon_active_color: "white"
                        track_color_active: app.ui.go
                        on_active: app.toggle_auto_update(self, self.active)

                MDBoxLayout:
                    orientation: "horizontal"
                    adaptive_height: True
                    spacing: dp(8)

                    MDButton:
                        size_hint_y: None
                        height: TOUCH
                        style: "tonal"
                        on_release: app.check_for_updates_manually()
                        MDButtonIcon:
                            icon: "cloud-search-outline"
                        MDButtonText:
                            text: "Check for Updates"

                    MDLabel:
                        id: current_version_lbl
                        text: f"Current: v{app.app_version}"
                        font_style: "Label"
                        role: "medium"
                        theme_text_color: "Secondary"
                        adaptive_height: True
                        pos_hint: {"center_y": 0.5}

            # Telephony & Dual-SIM Card
            MDBoxLayout:
                orientation: "vertical"
                adaptive_height: True
                radius: [dp(14)]
                padding: dp(14)
                spacing: dp(8)
                theme_bg_color: "Custom"
                md_bg_color: app.ui.card

                MDLabel:
                    text: "Telephony & Cellular"
                    font_style: "Title"
                    role: "small"
                    adaptive_height: True

                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "sim"
                    MDListItemHeadlineText:
                        text: "Preferred SIM Slot"
                    MDListItemSupportingText:
                        id: sim_slot_supporting_txt
                        text: "Auto-detect (System default)"
                    MDButton:
                        size_hint_y: None
                        height: TOUCH
                        id: sim_cycle_btn
                        style: "tonal"
                        pos_hint: {"center_y": 0.5}
                        on_release: app.cycle_sim_slot()
                        MDButtonText:
                            id: sim_cycle_btn_txt
                            text: "Auto"

            # Gateway Service Config Card
            MDBoxLayout:
                orientation: "vertical"
                adaptive_height: True
                radius: [dp(14)]
                padding: dp(14)
                spacing: dp(8)
                theme_bg_color: "Custom"
                md_bg_color: app.ui.card

                MDLabel:
                    text: "Gateway & Power"
                    font_style: "Title"
                    role: "small"
                    adaptive_height: True

                # Auto Start
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "rocket-launch"
                    MDListItemHeadlineText:
                        text: "Auto Start API Server"
                    MDListItemSupportingText:
                        text: "Launch gateway automatically on app startup"
                    MDSwitch:
                        id: auto_start_sw
                        pos_hint: {"center_y": 0.5}
                        icon_active: "check"
                        icon_inactive: "close"
                        icon_active_color: "white"
                        track_color_active: app.ui.go
                        on_active: app.toggle_auto_start(self, self.active)

                # Port Number
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "server-network"
                    MDListItemHeadlineText:
                        text: "Server Port"
                    MDListItemSupportingText:
                        text: "Port number (1025 - 65535)"
                    MDTextField:
                        id: port_no_inp
                        mode: "filled"
                        input_type: "number"
                        input_filter: 'int'
                        max_text_length: 5
                        size_hint_x: None
                        width: dp(90)
                        halign: "center"
                        pos_hint: {"center_y": 0.5}

                # Wake Lock
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "battery-charging"
                    MDListItemHeadlineText:
                        text: "Background WakeLock"
                    MDListItemSupportingText:
                        text: "Prevent CPU sleep when server is active"
                    MDSwitch:
                        id: wakelock_sw
                        pos_hint: {"center_y": 0.5}
                        icon_active: "check"
                        icon_inactive: "close"
                        icon_active_color: "white"
                        track_color_active: app.ui.go
                        on_active: app.toggle_wakelock_setting(self, self.active)

                # Battery optimisation (keeps the gateway alive while the screen is off)
                MDListItem:
                    on_release: app.open_battery_settings()
                    MDListItemLeadingIcon:
                        icon: "battery-heart-variant"
                    MDListItemHeadlineText:
                        text: "Keep running in background"
                    MDListItemSupportingText:
                        text: "Open battery settings and set OpenSMS to Unrestricted / Don't optimise"
                    MDListItemTrailingIcon:
                        icon: "open-in-new"

                # Dark Mode
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "theme-light-dark"
                    MDListItemHeadlineText:
                        text: "Dark Theme"
                    MDListItemSupportingText:
                        text: "Switch between Light and Dark mode"
                    MDSwitch:
                        id: dark_theme_sw
                        pos_hint: {"center_y": 0.5}
                        icon_active: "check"
                        icon_inactive: "close"
                        on_active: app.toggle_theme(self, self.active)

                # Reduced effects
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "motion-pause-outline"
                    MDListItemHeadlineText:
                        text: "Reduce animations"
                    MDListItemSupportingText:
                        text: "Switch screens instantly and keep loading placeholders still. Always on for low-memory phones and when system animations are off."
                    MDSwitch:
                        id: reduce_motion_sw
                        pos_hint: {"center_y": 0.5}
                        icon_active: "check"
                        icon_inactive: "close"
                        on_active: app.toggle_reduce_motion(self, self.active)

                # Dynamic colour (Android 12+)
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "palette-outline"
                    MDListItemHeadlineText:
                        text: "Match wallpaper colours"
                    MDListItemSupportingText:
                        text: "Use your wallpaper's colours for buttons and accents (Android 12 and newer)"
                    MDSwitch:
                        id: dynamic_color_sw
                        pos_hint: {"center_y": 0.5}
                        icon_active: "check"
                        icon_inactive: "close"
                        on_active: app.toggle_dynamic_color(self, self.active)

                # API Key Management
                MDListItem:
                    MDListItemLeadingIcon:
                        icon: "key"
                    MDListItemHeadlineText:
                        text: "Generate New API Key"
                    MDListItemSupportingText:
                        text: "Generate or cycle master authentication key"
                    MDFabButton:
                        icon: "autorenew"
                        style: "small"
                        theme_bg_color: "Custom"
                        md_bg_color: "orange"
                        pos_hint: {'center_y': 0.5}
                        on_release: app.new_api_key_pop()

''')

class SettingsBox(MDBoxLayout):
    is_programmatic = BooleanProperty(False)

class ApiKeyTxtbox(MDTextField):
    pass
