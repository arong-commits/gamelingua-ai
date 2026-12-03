"""The subtitle window: small, translucent, always on top, ignores mouse and keyboard.

It is an ordinary Qt window. It never touches the game process (no hook, injection or memory
access), so it appears over windowed / borderless games, not necessarily over exclusive
full screen.
"""
import logging
import math

from PySide6.QtCore import QPointF, QRect, Qt, Slot
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QTextLayout,
                           QTextOption)
from PySide6.QtWidgets import QWidget

from gamelingua.config import Config

logger = logging.getLogger(__name__)

PAD_X, PAD_Y = 8, 4                   # space between the background edge and the text
FONT_FAMILY = "Malgun Gothic"         # Korean font shipped with Windows

WINDOW_FLAGS = (Qt.FramelessWindowHint            # no title bar, buttons or border
                | Qt.WindowStaysOnTopHint
                | Qt.Tool                         # not shown in the taskbar
                | Qt.WindowTransparentForInput    # clicks go to the window below
                | Qt.WindowDoesNotAcceptFocus)    # never takes focus from the game


def _slice_utf16(text: str, start: int, length=None) -> str:
    """Qt counts positions in UTF-16 units, Python in characters (they differ for emoji)."""
    data = text.encode("utf-16-le")
    end = len(data) if length is None else 2 * (start + length)
    return data[2 * start:end].decode("utf-16-le", errors="ignore")


def wrap_text(text: str, font: QFont, width: float, max_lines: int) -> list:
    """Break `text` into lines. More than `max_lines` -> the last line ends with an ellipsis."""
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    spans = []
    layout.beginLayout()
    while len(spans) <= max_lines:     # one extra line tells us that the text does not fit
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        spans.append((line.textStart(), line.textLength()))
    layout.endLayout()
    lines = [_slice_utf16(text, s, n).strip() for s, n in spans[:max_lines]]
    if len(spans) > max_lines:
        rest = _slice_utf16(text, spans[max_lines - 1][0])
        lines[-1] = QFontMetricsF(font).elidedText(rest, Qt.ElideRight, width)
    return lines


def fit_lines(texts, font: QFont, width: float, max_lines: int) -> list:
    """Lines to draw, newest subtitle at the bottom. Older ones that do not fit are left out."""
    shown = []
    for text in reversed(texts):
        room = max_lines - len(shown)
        if room <= 0:
            break
        lines = wrap_text(text, font, width, max_lines)
        if len(lines) > room:
            break                      # never show half of an older subtitle
        shown = lines + shown
    return shown


class OverlayWindow(QWidget):
    """Draws what `SubtitleManager.changed` sends. Hidden while there is nothing to show."""

    def __init__(self, config: Config):
        super().__init__(None, WINDOW_FLAGS)
        self.config = config
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self._font = QFont(FONT_FAMILY)
        self._font.setPixelSize(config.overlay_font_size)
        metrics = QFontMetricsF(self._font)
        self._line_height = math.ceil(metrics.height())
        self._ascent = metrics.ascent()
        # A large font may leave room for fewer lines than configured, but always for one.
        self.max_lines = max(1, min(config.max_subtitle_lines,
                                    (config.overlay_max_height - 2 * PAD_Y) // self._line_height))
        self.lines = []
        self.paint_count = 0
        self._warned_screen = False

    def target_screen(self):
        screens = QGuiApplication.screens()
        index = self.config.overlay_screen
        if 0 <= index < len(screens):
            return screens[index]
        if index >= len(screens) and not self._warned_screen:
            self._warned_screen = True
            logger.warning("monitor %d not found (%d available); using the primary monitor",
                           index, len(screens))
        return QGuiApplication.primaryScreen()

    def geometry_for(self, lines, screen_rect: QRect) -> QRect:
        """Bottom-left placement: the window grows to the right and upwards."""
        metrics = QFontMetricsF(self._font)
        text_width = max(metrics.horizontalAdvance(line) for line in lines)
        width = min(self.config.overlay_max_width, math.ceil(text_width) + 2 * PAD_X)
        height = len(lines) * self._line_height + 2 * PAD_Y
        x = screen_rect.x() + self.config.overlay_margin_left
        y = screen_rect.y() + screen_rect.height() - self.config.overlay_margin_bottom - height
        # Large margins on a small screen must not push the window off the screen.
        x = max(screen_rect.x(), min(x, screen_rect.x() + screen_rect.width() - width))
        y = max(screen_rect.y(), y)
        return QRect(x, y, width, height)

    @Slot(list)
    def show_subtitles(self, texts) -> None:
        available = min(self.config.overlay_max_width,
                        self.target_screen().geometry().width()) - 2 * PAD_X
        lines = fit_lines(texts, self._font, available, self.max_lines)
        if not lines:
            self.lines = []
            self.hide()
            return
        # Position is recomputed every time, so monitor or resolution changes are picked up.
        geometry = self.geometry_for(lines, self.target_screen().geometry())
        if lines == self.lines and geometry == self.geometry() and self.isVisible():
            return                      # nothing changed: do not repaint
        self.lines = lines
        self.setGeometry(geometry)
        if not self.isVisible():
            self.show()
            self.raise_()               # above other top-most windows, without activating
        self.update()

    def paintEvent(self, event):
        self.paint_count += 1
        painter = QPainter(self)
        alpha = round(255 * self.config.overlay_background_opacity)
        painter.fillRect(self.rect(), QColor(0, 0, 0, alpha))   # only the background is see-through
        painter.setPen(QColor(255, 255, 255))
        painter.setFont(self._font)
        for i, line in enumerate(self.lines):
            painter.drawText(QPointF(PAD_X, PAD_Y + i * self._line_height + self._ascent), line)
        painter.end()
