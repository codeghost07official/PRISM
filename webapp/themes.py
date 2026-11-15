"""
J.L. FinCore web layer - the theme system (beyond the CBSE syllabus).

Every colour in the interface is a CSS variable. This file is the single place
those values are defined: base.html writes the current theme's variables into
the page, and core/analysis.py receives matching colours for its charts.

Accent colours chosen by users are adjusted here when needed, so buttons, links
and focus outlines stay readable whichever colour is picked.
"""

from functools import lru_cache

DEFAULT_THEME = "dark"
FIXED_TOKEN_NAMES = ("bg", "surface", "surface-2", "surface-3", "border", "input-border",
                     "text", "text-2", "muted", "income", "expense", "danger")

DARK_PIE = ["#e0904f", "#6f8cf0", "#c9b23f", "#b565a8", "#3fb0c0"]
LIGHT_PIE = ["#b4530f", "#3558c8", "#8a7300", "#96418a", "#0f7f8f"]


def _theme(label, category, description, effect, accent, scheme, bg, surface, surface_2, surface_3, border,
           input_border, text, text_2, muted, income, expense, danger, identity=None):
    return {
        "label": label, "category": category, "description": description, "effect": effect, "accent": accent,
        "scheme": scheme, "identity": identity or {},
        "colours": {"bg": bg, "surface": surface, "surface-2": surface_2, "surface-3": surface_3,
                    "border": border, "input-border": input_border, "text": text, "text-2": text_2,
                    "muted": muted, "income": income, "expense": expense, "danger": danger},
    }


# "identity" replaces any of the surface treatments worked out in _build_tokens.
THEMES = {
    "dark": _theme("Dark", "normal", "Deep black and charcoal with your own accent colour.", "Soft drifting glow in your accent", "#3ecf8e", "dark",
                   "#07080a", "#101214", "#171a1d", "#1f2326", "#272b2f", "#6d747a",
                   "#eef0f2", "#b9bfc4", "#979ea4", "#3ecf8e", "#ec9a5b", "#f2766e"),
    "light": _theme("Light", "normal", "Refined white and off-white with your own accent colour.", "Soft drifting wash of your accent", "#0f8a5f", "light",
                    "#f3f4f1", "#ffffff", "#f3f5f2", "#e9ece8", "#e1e4df", "#7a8580",
                    "#14181a", "#3f474a", "#566059", "#0b7a4f", "#ad5008", "#bb2d25",
                    identity={"sidebar-bg": "linear-gradient(180deg, #fdfdfb, #f7f8f5)"}),
    "white-teal": _theme("White & Teal", "special", "Crisp white with a calm, premium teal.", "Slow teal aurora and fine shimmering hairlines", "#0f766e", "light",
                         "#fbfefe", "#ffffff", "#edf6f5", "#dfeeed", "#d2e4e2", "#6f8f8d",
                         "#0d2a2b", "#2c4e50", "#4a676a", "#0f766e", "#a94f0c", "#b42318",
                         identity={"card-bg": "linear-gradient(180deg, #ffffff, #f8fcfc)",
                                   "sidebar-bg": "linear-gradient(180deg, #ffffff, #eef8f7)",
                                   "card-shadow": "0 1px 2px rgba(15, 118, 110, 0.06), 0 18px 36px -22px rgba(15, 118, 110, 0.32)",
                                   "card-shadow-hover": "0 2px 4px rgba(15, 118, 110, 0.08), 0 24px 44px -20px rgba(15, 118, 110, 0.42)",
                                   "ambient-a": "rgba(45, 190, 175, 0.26)", "ambient-b": "rgba(15, 118, 110, 0.14)",
                                   "ambient-solid": "#5ec9bd", "btn-bg": "linear-gradient(135deg, #0f766e, #0d8f85)"}),
    "midnight-silver": _theme("Midnight Blue & Silver", "special", "Deep navy with cool silver details.", "A beam of light passing over quiet stars", "#c9d2e3", "dark",
                              "#0a1122", "#111a30", "#18233d", "#202d4b", "#2a3857", "#7384a6",
                              "#ecf0f7", "#c3cbdb", "#a0abc2", "#7fd1ae", "#f0b070", "#f58a80",
                              identity={"card-bg": "linear-gradient(160deg, rgba(120, 150, 210, 0.09), transparent 45%), #111a30",
                                        "sidebar-bg": "linear-gradient(180deg, #0c142a, #080e1d)",
                                        "ambient-a": "rgba(90, 130, 220, 0.24)", "ambient-b": "rgba(150, 175, 225, 0.13)",
                                        "sheen": "rgba(200, 215, 245, 0.09)", "btn-bg": "linear-gradient(135deg, #dfe6f2, #aab6cc)"}),
    "emerald-champagne": _theme("Emerald & Champagne", "special", "Rich emerald with warm champagne gold.", "Gold flecks rising and a champagne shimmer", "#e6cf9c", "dark",
                                "#06231b", "#0b2f25", "#113a2e", "#174638", "#235544", "#6f9a88",
                                "#f7f1e3", "#ded6c1", "#b3bfac", "#8fe0b8", "#f2b27a", "#f7958a",
                                identity={"card-bg": "linear-gradient(155deg, rgba(230, 207, 156, 0.07), transparent 50%), #0b2f25",
                                          "sidebar-bg": "linear-gradient(180deg, #082a20, #051c16)",
                                          "ambient-a": "rgba(230, 207, 156, 0.15)", "ambient-b": "rgba(40, 170, 125, 0.18)",
                                          "sheen": "rgba(240, 222, 175, 0.13)", "btn-bg": "linear-gradient(135deg, #f0dfb6, #d8bb7c)"}),
    "burgundy-rose": _theme("Burgundy & Rose Gold", "special", "Dark burgundy with soft rose gold.", "Warm breathing light and rose-gold reflections", "#e7b094", "dark",
                            "#1d0a12", "#2a101b", "#351624", "#421d2e", "#57293d", "#a17585",
                            "#faeeee", "#e5d0d2", "#c4a8ae", "#9fdcb4", "#f5c27a", "#ff9a8f",
                            identity={"card-bg": "linear-gradient(150deg, rgba(231, 176, 148, 0.08), transparent 55%), #2a101b",
                                      "sidebar-bg": "linear-gradient(180deg, #230c16, #16070e)",
                                      "ambient-a": "rgba(231, 150, 130, 0.22)", "ambient-b": "rgba(150, 40, 80, 0.26)",
                                      "sheen": "rgba(245, 205, 185, 0.14)", "btn-bg": "linear-gradient(135deg, #f0c4ac, #d99a7c)"}),
    "graphite-copper": _theme("Graphite & Copper", "special", "Industrial graphite with burnished copper.", "Brushed metal and a copper light on the rail", "#d98a56", "dark",
                              "#15171a", "#1e2125", "#272b30", "#31363c", "#3b4147", "#7f868e",
                              "#f1f1ef", "#cbced1", "#a9aeb3", "#7fd1a0", "#f0bb78", "#f58a80",
                              identity={"card-bg": "linear-gradient(180deg, #24282d, #1e2125)",
                                        "sidebar-bg": "linear-gradient(180deg, #1b1e22, #121417)",
                                        "ambient-a": "rgba(217, 138, 86, 0.11)", "ambient-b": "rgba(150, 160, 170, 0.07)",
                                        "sheen": "rgba(255, 255, 255, 0.05)", "btn-bg": "linear-gradient(180deg, #e39a68, #c97a48)"}),
    "christmas": _theme("Christmas Special", "special", "Pine green and berry red, festive but tasteful.", "Drifting snow and a soft string of lights", "#e8685c", "dark",
                        "#0e1f17", "#15291f", "#1c3429", "#244033", "#2f4f40", "#7a9a8a",
                        "#f6f3e8", "#d9d8c8", "#b0bba9", "#8fdcaa", "#f2c14e", "#ff9b8c",
                        identity={"card-bg": "linear-gradient(170deg, rgba(232, 104, 92, 0.06), transparent 45%), #15291f",
                                  "sidebar-bg": "linear-gradient(180deg, #11261c, #0b1a13)",
                                  "ambient-a": "rgba(232, 104, 92, 0.16)", "ambient-b": "rgba(242, 193, 78, 0.10)",
                                  "btn-bg": "linear-gradient(135deg, #ee7a6e, #dc5549)"}),
    "diwali": _theme("Diwali Special", "special", "Midnight indigo and royal purple, lit with gold and saffron.", "Fireworks in the night sky and glowing diyas", "#f5b942", "dark",
                     "#0c0a26", "#17123a", "#211a4b", "#2b235c", "#3b3170", "#8d82bb",
                     "#fbf3df", "#e2d8c5", "#bbb0c8", "#8fe3b0", "#ffc27a", "#ff9c8f",
                     identity={"card-bg": "linear-gradient(155deg, rgba(245, 185, 66, 0.09), transparent 48%), #17123a",
                               "sidebar-bg": "linear-gradient(180deg, #161038, #0a0720)",
                               "ambient-a": "rgba(126, 72, 214, 0.26)", "ambient-b": "rgba(245, 150, 50, 0.13)",
                               "sheen": "rgba(255, 220, 150, 0.14)", "btn-bg": "linear-gradient(135deg, #ffd27a, #f0a12e)"}),
}


# ---------------------------------------------------------------------------
# Colour arithmetic
# ---------------------------------------------------------------------------

def _to_rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _to_hex(rgb):
    return "#%02x%02x%02x" % tuple(round(part) for part in rgb)


def _luminance(colour):
    parts = []
    for part in _to_rgb(colour):
        value = part / 255
        parts.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first, second):
    """The WCAG contrast ratio of two colours (1 to 21)."""
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _mix(colour, other, amount):
    start, end = _to_rgb(colour), _to_rgb(other)
    return _to_hex([a + (b - a) * amount for a, b in zip(start, end)])


def _alpha(colour, opacity):
    red, green, blue = _to_rgb(colour)
    return f"rgba({red}, {green}, {blue}, {opacity})"


def _readable_against(colour, backgrounds, target):
    """Move a colour towards white or black until it has enough contrast with
    every background. The closest readable version of the colour is returned."""
    darkest = min(_luminance(background) for background in backgrounds)
    towards = "#ffffff" if darkest < 0.18 else "#000000"
    for step in range(0, 101, 2):
        candidate = _mix(colour, towards, step / 100)
        if all(contrast(candidate, background) >= target for background in backgrounds):
            return candidate
    return towards


def _best_text_on(colour):
    return "#000000" if contrast(colour, "#000000") >= contrast(colour, "#ffffff") else "#ffffff"


# ---------------------------------------------------------------------------
# Building the CSS variables and chart colours
# ---------------------------------------------------------------------------

def is_valid_theme(theme):
    return theme in THEMES


def accent_is_customisable(theme):
    return THEMES[theme]["category"] == "normal"


def _accent_for(theme, accent):
    if accent and accent_is_customisable(theme):
        return accent
    return THEMES[theme]["accent"]


@lru_cache(maxsize=256)
def _build_tokens(theme, accent):
    settings = THEMES[theme]
    colours = settings["colours"]
    is_dark = settings["scheme"] == "dark"
    surfaces = [colours["bg"], colours["surface"], colours["surface-2"], colours["surface-3"]]
    chosen = _accent_for(theme, accent)

    accent_fill = _readable_against(chosen, surfaces[:2], 3.0)      # buttons, active controls
    accent_text = _readable_against(chosen, surfaces, 4.5)          # links, labels, focus outlines
    on_accent = _best_text_on(accent_fill)
    hover_target = "#ffffff" if on_accent == "#000000" else "#000000"

    tokens = dict(colours)
    tokens.update({
        "color-scheme": settings["scheme"],
        "accent": accent_fill,
        "accent-strong": _mix(accent_fill, hover_target, 0.14),
        "accent-text": accent_text,
        "on-accent": on_accent,
        "accent-soft": _alpha(accent_fill, 0.14),
        "accent-ring": _alpha(accent_fill, 0.45),
        "income-soft": _alpha(colours["income"], 0.13),
        "income-ring": _alpha(colours["income"], 0.32),
        "expense-soft": _alpha(colours["expense"], 0.13),
        "expense-ring": _alpha(colours["expense"], 0.32),
        "danger-soft": _alpha(colours["danger"], 0.13),
        "danger-ring": _alpha(colours["danger"], 0.42),
        "on-danger": _best_text_on(colours["danger"]),
        "sidebar-bg": _mix(colours["bg"], "#000000", 0.35) if is_dark else colours["surface"],
        "topbar-bg": _alpha(colours["bg"], 0.92),
        "overlay": "rgba(0, 0, 0, 0.66)" if is_dark else "rgba(15, 20, 18, 0.48)",
        "shadow": "rgba(0, 0, 0, 0.6)" if is_dark else "rgba(15, 20, 18, 0.18)",
        "accent-glow": _alpha(accent_fill, 0.42),
        "ambient-a": _alpha(accent_fill, 0.13 if is_dark else 0.15),
        "ambient-b": _alpha(accent_fill, 0.06 if is_dark else 0.08),
        "ambient-solid": accent_fill,
        "sheen": _alpha("#ffffff", 0.08 if is_dark else 0.7),
        "btn-bg": f"linear-gradient(180deg, {_mix(accent_fill, hover_target, 0.1)}, {accent_fill})",
        "card-bg": f"linear-gradient(180deg, {_alpha('#ffffff', 0.03 if is_dark else 0)}, transparent 140px), {colours['surface']}",
        "card-edge": "inset 0 1px 0 rgba(255, 255, 255, 0.05)" if is_dark else "inset 0 1px 0 #ffffff",
        "card-shadow": ("0 1px 2px rgba(0, 0, 0, 0.45), 0 16px 34px -22px rgba(0, 0, 0, 0.85)" if is_dark
                        else "0 1px 2px rgba(20, 25, 22, 0.05), 0 16px 32px -22px rgba(20, 25, 22, 0.22)"),
        "card-shadow-hover": ("0 2px 4px rgba(0, 0, 0, 0.5), 0 22px 42px -20px rgba(0, 0, 0, 0.95)" if is_dark
                              else "0 2px 4px rgba(20, 25, 22, 0.07), 0 22px 40px -20px rgba(20, 25, 22, 0.3)"),
    })
    tokens.update(settings["identity"])
    return tokens


def tokens_for(theme, accent=None):
    """All CSS variables for a theme, as a dictionary."""
    return dict(_build_tokens(theme, accent))


def css_for(theme, accent=None, selector=":root"):
    """The same variables written as a CSS rule. Every value comes from this file
    or from a colour already validated as #rrggbb, so it is safe to place in a page."""
    lines = [f"--{name}: {value};" for name, value in _build_tokens(theme, accent).items()]
    scheme = _build_tokens(theme, accent)["color-scheme"]
    return f"{selector} {{ color-scheme: {scheme}; {' '.join(lines)} }}"


def accent_was_adjusted(theme, accent):
    tokens = _build_tokens(theme, accent)
    return tokens["accent"] != accent.lower()


def chart_colours(theme, accent=None):
    """The colours core/analysis.py uses, so charts match the theme."""
    tokens = _build_tokens(theme, accent)
    return {
        "background": tokens["surface"],
        "title": tokens["text"],
        "text": tokens["text-2"],
        "muted": tokens["muted"],
        "grid": tokens["border"],
        "income": tokens["income"],
        "expense": tokens["expense"],
        "net": tokens["text-2"],
        "overspent": tokens["danger"],
        "accent": tokens["accent-text"],
        "pie": DARK_PIE if THEMES[theme]["scheme"] == "dark" else LIGHT_PIE,
    }
