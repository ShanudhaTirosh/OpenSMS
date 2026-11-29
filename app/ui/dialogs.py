"""Dialog helpers for the Kivy side of the design system."""
from kivy.core.window import Window
from kivy.metrics import dp
from kivymd.uix.dialog import MDDialogButtonContainer
from kivymd.uix.gridlayout import MDGridLayout

from ui.tokens import SP_SM, control_font_factor


def stacked_actions(buttons, narrow_below: float = 400):
    """
    Action buttons for dialogs with three or more actions. A single horizontal row clips off the screen on phones
    (4 text buttons need ~430 dp), so the buttons go into a grid: two per row on wide screens, one per row on narrow.
    """
    cols = 2 if Window.width >= dp(narrow_below) * control_font_factor() else 1
    grid = MDGridLayout(*buttons, cols=cols, adaptive_height=True, spacing=dp(SP_SM), size_hint_x=1)
    return MDDialogButtonContainer(grid)
