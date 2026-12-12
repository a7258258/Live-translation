"""永遠置頂、可拖曳的聊天式字幕視窗。"""

from __future__ import annotations

import ctypes
import queue
import tkinter as tk
from collections import deque

import theme

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TOOLWINDOW = 0x00000080
PANEL_WIDTH = 940
PANEL_HEIGHT = 640
HISTORY_LIMIT = 10
SUBTITLE_LINES = 3
GRIP = 5
MIN_WIDTH = 520
MIN_HEIGHT = 360
WINDOW_ALPHA = 1.0
TRANSPARENT_KEY = "#010101"
OUTLINE_COLOR = "#000000"
OUTLINE_RADIUS = 2
ORIGINAL_OUTLINE_RADIUS = 1
TEXT_PAD_X = 18
TEXT_PAD_Y = 14
LINE_GAP = 8


class SubtitleOverlay:
    """
    text_queue: 主程式把 (原文, 中文) 丟進來。
    show_original: 要不要同時顯示原文。
    controls: 主程式把控制項放進這一列，維持單一視窗。
    """

    def __init__(
        self,
        root: tk.Tk,
        text_queue: queue.Queue,
        show_original: tk.BooleanVar,
        font_size: tk.IntVar,
    ):
        self.root = root
        self.text_queue = text_queue
        self.show_original = show_original
        self.font_size = font_size
        self.history: deque[tuple[str, str]] = deque(maxlen=HISTORY_LIMIT)
        self._drag_x = 0
        self._drag_y = 0
        self._chrome_visible = False
        self._hide_job: str | None = None
        self._grips: list[tk.Frame] = []

        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", WINDOW_ALPHA)
        self.root.attributes("-transparentcolor", TRANSPARENT_KEY)
        self.root.configure(
            bg=TRANSPARENT_KEY,
            highlightthickness=0,
        )

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(PANEL_WIDTH, screen_w - 40)
        height = min(PANEL_HEIGHT, screen_h - 80)
        x = max(20, (screen_w - width) // 2)
        y = max(20, screen_h - height - 50)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

        self._top_bar = tk.Frame(self.root, bg=theme.BORDER)
        header = tk.Frame(self._top_bar, bg=theme.HEADER)
        header.pack(fill="x")

        self.status_dot = tk.Canvas(
            header,
            width=10,
            height=10,
            bg=theme.HEADER,
            highlightthickness=0,
        )
        self._dot = self.status_dot.create_oval(1, 1, 9, 9, fill=theme.MUTED, outline="")
        self.status_dot.pack(side="left", padx=(14, 8))

        self.header = tk.Label(
            header,
            text="Live-translation",
            fg=theme.TEXT,
            bg=theme.HEADER,
            font=(theme.CJK_FONT, 11, "bold"),
            anchor="w",
        )
        self.header.pack(side="left", pady=10)

        self.hint = tk.Label(
            header,
            text="按住標題列拖曳 · 邊緣可縮放",
            fg=theme.MUTED,
            bg=theme.HEADER,
            font=(theme.UI_FONT, 9),
        )
        self.hint.pack(side="left", padx=10)

        self.close_btn = tk.Label(
            header,
            text="✕",
            fg=theme.MUTED,
            bg=theme.HEADER,
            font=(theme.UI_FONT, 12),
            padx=14,
            pady=8,
            cursor="hand2",
        )
        self.close_btn.pack(side="right")
        self.close_btn.bind("<Button-1>", lambda _: self.root.destroy())
        self.close_btn.bind("<Enter>", lambda _: self.close_btn.config(fg=theme.DANGER))
        self.close_btn.bind("<Leave>", lambda _: self.close_btn.config(fg=theme.MUTED))

        tk.Frame(self._top_bar, bg=theme.BORDER, height=1).pack(fill="x")

        self._bottom_bar = tk.Frame(self.root, bg=theme.BORDER)
        tk.Frame(self._bottom_bar, bg=theme.BORDER, height=1).pack(fill="x")
        self.controls = tk.Frame(self._bottom_bar, bg=theme.PANEL)
        self.controls.pack(fill="x")

        self._chat_area = tk.Frame(self.root, bg=TRANSPARENT_KEY)
        self._chat_area.pack(fill="both", expand=True)

        self.chat = tk.Canvas(
            self._chat_area,
            bg=TRANSPARENT_KEY,
            highlightthickness=0,
            bd=0,
        )
        self.chat.pack(side="left", fill="both", expand=True)
        self.chat.bind("<Configure>", lambda _: self._render())

        for widget in (header, self.header, self.hint, self.status_dot, self.chat):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)

        self.root.bind("<Enter>", self._on_enter)
        self.root.bind("<Leave>", self._on_leave)
        self._build_grips()
        self.root.update_idletasks()
        self._apply_window_style()
        self.show_original.trace_add("write", lambda *_: self._render())
        self.font_size.trace_add("write", lambda *_: self._render())
        self._render()
        self._poll()

    def _build_grips(self) -> None:
        """視窗四邊與四角鋪上細長的抓取條，滑過會變成縮放游標。"""
        specs = (
            ("n", {"relx": 0, "rely": 0, "relwidth": 1, "height": GRIP, "anchor": "nw"}, "size_ns"),
            ("s", {"relx": 0, "rely": 1, "relwidth": 1, "height": GRIP, "anchor": "sw"}, "size_ns"),
            ("w", {"relx": 0, "rely": 0, "relheight": 1, "width": GRIP, "anchor": "nw"}, "size_we"),
            ("e", {"relx": 1, "rely": 0, "relheight": 1, "width": GRIP, "anchor": "ne"}, "size_we"),
            ("nw", {"relx": 0, "rely": 0, "width": GRIP * 3, "height": GRIP * 3, "anchor": "nw"}, "size_nw_se"),
            ("ne", {"relx": 1, "rely": 0, "width": GRIP * 3, "height": GRIP * 3, "anchor": "ne"}, "size_ne_sw"),
            ("sw", {"relx": 0, "rely": 1, "width": GRIP * 3, "height": GRIP * 3, "anchor": "sw"}, "size_ne_sw"),
            ("se", {"relx": 1, "rely": 1, "width": GRIP * 3, "height": GRIP * 3, "anchor": "se"}, "size_nw_se"),
        )
        for edge, place_args, cursor in specs:
            grip = tk.Frame(self.root, bg=TRANSPARENT_KEY, cursor=cursor)
            grip.place(**place_args)
            grip.bind("<Button-1>", lambda event, e=edge: self._start_resize(event, e))
            grip.bind("<B1-Motion>", self._on_resize)
            self._grips.append(grip)

    def _start_resize(self, event, edge: str) -> None:
        self._resize_edge = edge
        self._resize_geom = (
            self.root.winfo_x(),
            self.root.winfo_y(),
            self.root.winfo_width(),
            self.root.winfo_height(),
        )
        self._resize_ptr = (event.x_root, event.y_root)

    def _on_resize(self, event) -> None:
        x, y, width, height = self._resize_geom
        dx = event.x_root - self._resize_ptr[0]
        dy = event.y_root - self._resize_ptr[1]
        if "e" in self._resize_edge:
            width = max(MIN_WIDTH, width + dx)
        if "w" in self._resize_edge:
            new_width = max(MIN_WIDTH, width - dx)
            x += width - new_width
            width = new_width
        if "s" in self._resize_edge:
            height = max(MIN_HEIGHT, height + dy)
        if "n" in self._resize_edge:
            new_height = max(MIN_HEIGHT, height - dy)
            y += height - new_height
            height = new_height
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _apply_window_style(self) -> None:
        inner = self.root.winfo_id()
        hwnd = ctypes.windll.user32.GetParent(inner) or inner
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)

    def set_state(self, state: str) -> None:
        """idle / running / error 對應標題列的狀態燈顏色。"""
        colors = {"idle": theme.MUTED, "running": theme.OK, "error": theme.DANGER}
        self.status_dot.itemconfig(self._dot, fill=colors.get(state, theme.MUTED))

    def set_alpha(self, alpha: float) -> None:
        self.root.attributes("-alpha", alpha)

    def _on_enter(self, _event=None) -> None:
        if self._hide_job is not None:
            self.root.after_cancel(self._hide_job)
            self._hide_job = None
        if not self._chrome_visible:
            self._top_bar.pack(fill="x", side="top", before=self._chat_area)
            self._bottom_bar.pack(fill="x", side="bottom", before=self._chat_area)
            for grip in self._grips:
                grip.config(bg=theme.BORDER)
            self._chrome_visible = True

    def _on_leave(self, _event=None) -> None:
        if self._hide_job is not None:
            self.root.after_cancel(self._hide_job)
        self._hide_job = self.root.after(250, self._check_hide)

    def _check_hide(self) -> None:
        self._hide_job = None
        px, py = self.root.winfo_pointerxy()
        x = self.root.winfo_rootx()
        y = self.root.winfo_rooty()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        if x <= px <= x + w and y <= py <= y + h:
            return
        if self.root.winfo_containing(px, py) is not None:
            return
        if self._chrome_visible:
            self._top_bar.pack_forget()
            self._bottom_bar.pack_forget()
            for grip in self._grips:
                grip.config(bg=TRANSPARENT_KEY)
            self._chrome_visible = False

    def _start_drag(self, event) -> None:
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def _on_drag(self, event) -> None:
        self.root.geometry(f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}")

    def clear(self) -> None:
        self.history.clear()
        self._render()

    def _outline_offsets(self, radius: int) -> list[tuple[int, int]]:
        """回傳半徑內所有需要畫黑色外框的偏移量（不含中心點）。"""
        return [
            (dx, dy)
            for dx in range(-radius, radius + 1)
            for dy in range(-radius, radius + 1)
            if (dx, dy) != (0, 0) and dx * dx + dy * dy <= radius * radius
        ]

    def _draw_outlined(self, x, y, text, font, fill, radius, anchor, width):
        """先用黑色在周圍偏移繪製當作外框，再疊上主文字。回傳主文字的邊界框。"""
        for dx, dy in self._outline_offsets(radius):
            self.chat.create_text(
                x + dx, y + dy, text=text, font=font, fill=OUTLINE_COLOR,
                anchor=anchor, width=width, justify="left",
            )
        item = self.chat.create_text(
            x, y, text=text, font=font, fill=fill,
            anchor=anchor, width=width, justify="left",
        )
        return self.chat.bbox(item)

    def _render(self) -> None:
        size = self.font_size.get()
        self.chat.delete("all")
        canvas_w = self.chat.winfo_width()
        canvas_h = self.chat.winfo_height()
        width = max(1, canvas_w - TEXT_PAD_X * 2)

        if not self.history:
            self._draw_outlined(
                canvas_w // 2, canvas_h // 2, "等待影片聲音…", (theme.CJK_FONT, 13),
                theme.MUTED, OUTLINE_RADIUS, "center", width,
            )
            return

        bottom = canvas_h - TEXT_PAD_Y
        recent = list(self.history)[-SUBTITLE_LINES:]
        for original, chinese in reversed(recent):
            if bottom < 0:
                break
            box = self._draw_outlined(
                TEXT_PAD_X, bottom, chinese or original, (theme.CJK_FONT, size, "bold"),
                theme.TEXT, OUTLINE_RADIUS, "sw", width,
            )
            bottom = box[1] - LINE_GAP
            if self.show_original.get() and original:
                box = self._draw_outlined(
                    TEXT_PAD_X, bottom, original, (theme.UI_FONT, max(10, size - 13)),
                    theme.MUTED, ORIGINAL_OUTLINE_RADIUS, "sw", width,
                )
                bottom = box[1] - LINE_GAP

    def _poll(self) -> None:
        changed = False
        while True:
            try:
                self.history.append(self.text_queue.get_nowait())
                changed = True
            except queue.Empty:
                break
        if changed:
            self._render()
        self.root.after(120, self._poll)
