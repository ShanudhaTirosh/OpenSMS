"""Small reusable widgets shared by the Messages and API screens."""
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText, MDButtonIcon

from kivy.lang import Builder
from kivymd.app import MDApp
import ui.kv  # noqa: F401  (KV globals SP_*, R_*, TOUCH)
from ui.tokens import palette
from kivy.properties import ObjectProperty, StringProperty, ColorProperty, BooleanProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.widget import Widget

Builder.load_string('''
<StatusChip>:
    orientation: "horizontal"
    adaptive_size: True
    padding: dp(10), dp(6)
    spacing: dp(6)
    radius: [dp(12)]
    theme_bg_color: "Custom"
    md_bg_color: [root.chip_color[0], root.chip_color[1], root.chip_color[2], 0.18]
    pos_hint: {"center_y": 0.5}

    MDIcon:
        icon: root.icon
        theme_icon_color: "Custom"
        icon_color: root.chip_color
        font_size: dp(18)
        size_hint: None, None
        size: dp(18), dp(18)
        pos_hint: {"center_y": 0.5}

    MDLabel:
        text: root.text
        theme_text_color: "Custom"
        text_color: root.chip_color
        font_style: "Label"
        role: "medium"
        adaptive_size: True
        pos_hint: {"center_y": 0.5}

<EmptyState>:
    orientation: "vertical"
    adaptive_height: True
    padding: SP_XL, SP_XXL, SP_XL, SP_XL
    spacing: SP_SM

    MDIcon:
        icon: root.icon
        pos_hint: {"center_x": 0.5}
        theme_icon_color: "Secondary"
        font_size: sp(48)

    MDLabel:
        text: root.title
        halign: "center"
        font_style: "Title"
        role: "medium"
        adaptive_height: True

    MDLabel:
        text: root.subtitle
        halign: "center"
        font_style: "Body"
        role: "medium"
        theme_text_color: "Secondary"
        adaptive_height: True

    MDButton:
        style: "tonal"
        size_hint: None, None
        height: TOUCH if root.action_text else 0
        opacity: 1 if root.action_text else 0
        disabled: not root.action_text
        pos_hint: {"center_x": 0.5}
        on_release: root.run_action()

        MDButtonText:
            text: root.action_text

<MetricTile>:
    orientation: "vertical"
    adaptive_height: True
    radius: [R_MD]
    padding: SP_MD
    spacing: SP_XS
    theme_bg_color: "Custom"
    md_bg_color: app.ui.success_bg if root.tone == "success" else (app.ui.info_bg if root.tone == "info" else app.ui.warning_bg)

    MDLabel:
        text: root.label
        font_style: "Label"
        role: "small"
        theme_text_color: "Secondary"
        adaptive_height: True

    MDLabel:
        text: root.value
        font_style: "Title"
        role: "large" if root.width >= dp(96) else "medium"
        theme_text_color: "Custom"
        text_color: app.ui.success if root.tone == "success" else (app.ui.info if root.tone == "info" else app.ui.warning)
        adaptive_height: True

<StatusBadge>:
    orientation: "horizontal"
    size_hint: 1, None
    height: max(self.minimum_height, TOUCH)
    padding: SP_MD, SP_SM
    spacing: SP_SM
    radius: [R_XL]
    theme_bg_color: "Custom"
    md_bg_color: root.bg_color
    theme_line_color: "Custom"
    line_color: root.tone_color
    line_width: dp(1)

    MDIcon:
        icon: root.icon
        theme_icon_color: "Custom"
        icon_color: root.tone_color
        size_hint: None, None
        size: SP_XL, SP_XL
        pos_hint: {"center_y": 0.5}

    MDLabel:
        text: root.text
        theme_text_color: "Custom"
        text_color: root.tone_color
        font_style: "Label"
        role: "medium"
        adaptive_height: True
        pos_hint: {"center_y": 0.5}

<SkeletonRow>:
    size_hint_y: None
    height: dp(76)
    radius: [R_MD]
    theme_bg_color: "Custom"
    md_bg_color: app.ui.skeleton
    opacity: app.motion.pulse   # one shared pulse (ui/motion.py); fixed at 1.0 when effects are reduced
''')


class StatusChip(MDBoxLayout):
    text = StringProperty("")
    icon = StringProperty("help-circle-outline")
    chip_color = ColorProperty([0.5, 0.5, 0.5, 1])


class EmptyState(MDBoxLayout):
    """Icon + title + hint, with an optional action button (set action_text and action_callback): 'Retry', 'Clear filters'..."""
    icon = StringProperty("inbox-outline")
    title = StringProperty("")
    subtitle = StringProperty("")
    action_text = StringProperty("")
    action_callback = ObjectProperty(None, allownone=True)

    def run_action(self):
        if callable(self.action_callback):
            self.action_callback()

    def on_parent(self, instance, parent):
        motion = getattr(MDApp.get_running_app(), "motion", None)
        if parent is not None and motion is not None:
            motion.fade_in(self)          # a short opacity fade; nothing when effects are reduced


class MetricTile(MDBoxLayout):
    """A small labelled figure on a tinted tile. tone: success | info | warning."""
    label = StringProperty("")
    value = StringProperty("")
    tone = StringProperty("info")


class StatusBadge(ButtonBehavior, MDBoxLayout):
    """Tappable status pill: icon + text that wraps on narrow screens (never clips), at least 48 dp tall."""
    text = StringProperty("")
    icon = StringProperty("information-outline")
    tone_color = ColorProperty([0.5, 0.5, 0.5, 1])
    bg_color = ColorProperty([0, 0, 0, 0])


class SkeletonRow(MDBoxLayout):
    """Placeholder shown while the first page of a list loads. Rows share one pulse; it runs only while any row is on screen."""
    _pulsing = False

    def on_parent(self, instance, parent):
        app = MDApp.get_running_app()
        motion = getattr(app, "motion", None)
        if motion is None:
            return
        if parent is not None and not self._pulsing:
            self._pulsing = True
            motion.acquire_pulse()
        elif parent is None and self._pulsing:
            self._pulsing = False
            motion.release_pulse()


def card_color(theme_style: str):
    return list(palette(theme_style).card)
