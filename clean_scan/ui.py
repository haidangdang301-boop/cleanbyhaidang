"""Hello Kitty themed Tkinter desktop UI & animated splash screen for clean by haidang."""

from __future__ import annotations

import ctypes
import math
import os
import random
import shutil
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Dict, List, Optional

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover
    Image = None
    ImageTk = None

from . import APP_NAME, resource_path
from .installed_apps import get_fixed_drives
from .models import ALL_CATEGORIES, RISK_SAFE, ScanItem, format_size
from .recycle_bin import is_admin, open_in_explorer, relaunch_as_admin, send_path_to_recycle_bin
from .scanner import CleanScanner
from .sound import SoundPlayer


# Hello Kitty pastel palette
HK_BG = "#FFF0F5"          # Strawberry milk cream
HK_SURFACE = "#FFE0EC"     # Soft blush pink
HK_CARD = "#FFFFFF"        # Crisp white
HK_BORDER = "#F9A8D4"      # Pastel pink border
HK_PINK = "#FF4D8D"        # Classic Hello Kitty pink
HK_PINK_DARK = "#E11D68"   # Deep berry pink hover
HK_PINK_SOFT = "#FFD1E3"   # Secondary button surface
HK_PINK_HOVER = "#FFB8D4"  # Secondary button hover
HK_TEXT = "#4A152B"        # Berry dark text
HK_MUTED = "#8C4261"       # Muted rose text
HK_OUTLINE = "#2D1622"     # Kitty dark outline
HK_YELLOW = "#FFC82C"      # Kitty yellow nose
HK_ACCENT_OK = "#10B981"
HK_ACCENT_WARN = "#D97706"


def _enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _apply_window_icon(window: tk.Misc) -> None:
    """Apply the Hello Kitty .ico and .png icon to a Tk window."""
    ico = resource_path(os.path.join("assets", "hello_kitty.ico"))
    png = resource_path(os.path.join("assets", "hello_kitty.png"))
    try:
        if os.path.exists(ico):
            window.iconbitmap(default=ico)
    except Exception:
        pass
    try:
        if os.path.exists(png):
            img = tk.PhotoImage(file=png)
            window.iconphoto(True, img)
            window._hk_icon_ref = img  # prevent GC
    except Exception:
        pass


class KittySpriteBank:
    """Loads and pre-renders smooth rotated 3D Hello Kitty PhotoImage frames."""

    def __init__(self, master: tk.Misc) -> None:
        self.master = master
        self.wave_frames: List[tk.PhotoImage] = []
        self.happy_frames: List[tk.PhotoImage] = []
        self.header_frames: List[tk.PhotoImage] = []
        self._load_all()

    def _build_tilted_frames(self, rel_path: str, max_height: int, angles: tuple[float, ...]) -> List[tk.PhotoImage]:
        full_path = resource_path(rel_path)
        if not os.path.exists(full_path):
            return []
        frames: List[tk.PhotoImage] = []
        if Image is not None and ImageTk is not None:
            img = Image.open(full_path).convert("RGBA")
            w, h = img.size
            scale = max_height / float(h)
            resized = img.resize((max(1, int(w * scale)), max_height), Image.Resampling.LANCZOS)
            for ang in angles:
                rotated = resized.rotate(ang, resample=Image.Resampling.BICUBIC, expand=True)
                frames.append(ImageTk.PhotoImage(rotated, master=self.master))
        else:
            frames.append(tk.PhotoImage(file=full_path, master=self.master))
        return frames

    def _load_all(self) -> None:
        self.wave_frames = self._build_tilted_frames(
            os.path.join("assets", "kitty_wave.png"),
            max_height=128,
            angles=(-5.0, -2.5, 0.0, 2.5, 5.0, 2.5, 0.0, -2.5),
        )
        self.happy_frames = self._build_tilted_frames(
            os.path.join("assets", "kitty_happy.png"),
            max_height=134,
            angles=(-4.0, 0.0, 4.0, 0.0),
        )
        self.header_frames = self._build_tilted_frames(
            os.path.join("assets", "kitty_header.png"),
            max_height=56,
            angles=(-4.0, -2.0, 0.0, 2.0, 4.0, 2.0, 0.0, -2.0),
        )

    @staticmethod
    def pick_frame(frames: List[tk.PhotoImage], step: int) -> Optional[tk.PhotoImage]:
        if not frames:
            return None
        return frames[step % len(frames)]


class HelloKittySplash:
    """Centered animated Hello Kitty splash screen shown before entering clean by haidang."""

    def __init__(self, root: tk.Tk, sprites: KittySpriteBank, on_finish, sound: Optional[SoundPlayer] = None) -> None:
        self.root = root
        self.sprites = sprites
        self.on_finish = on_finish
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        _apply_window_icon(self.win)

        width, height = 520, 350
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        x = (sw - width) // 2
        y = (sh - height) // 2
        self.win.geometry(f"{width}x{height}+{x}+{y}")

        # Transparent border trick on Windows so card has crisp rounded corners
        trans_key = "#010101"
        self.win.configure(bg=trans_key)
        try:
            self.win.wm_attributes("-transparentcolor", trans_key)
        except tk.TclError:
            trans_key = HK_BG

        self.canvas = tk.Canvas(self.win, width=width, height=height, bg=trans_key, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.total_frames = 56
        self.frame = 0
        if sound is not None:
            self.win.after(120, lambda: sound.play("kitty_startup.wav"))
        self._animate()

    def _draw_rounded_card(self, x1: int, y1: int, x2: int, y2: int, r: int, **kwargs) -> None:
        pts = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]
        self.canvas.create_polygon(pts, smooth=True, **kwargs)

    def _animate(self) -> None:
        self.canvas.delete("all")
        w, h = 520, 350

        # Card background & pastel border
        self._draw_rounded_card(8, 8, w - 8, h - 8, 28, fill=HK_BG, outline=HK_PINK, width=4)
        self._draw_rounded_card(18, 18, w - 18, h - 18, 22, fill=HK_CARD, outline=HK_PINK_SOFT, width=2)

        progress = self.frame / float(self.total_frames)
        phase = self.frame * 0.25

        # Kitty walks/bounces smoothly across the center stage using 3D sprites
        kitty_x = 125 + (260 - 125) * min(1.0, progress * 1.45)
        bounce = abs(math.sin(phase * 1.3)) * 14
        kitty_y = 114 - bounce

        # Soft floor shadow under Kitty
        shadow_w = 46 - bounce * 0.8
        self.canvas.create_oval(kitty_x - shadow_w, 174, kitty_x + shadow_w, 184, fill="#FFD6E7", outline="")

        # Floating Hello Kitty hearts & sparkles
        for idx, (hx, base_y, sym, col) in enumerate([
            (92, 92, "♥", "#FF77A8"),
            (422, 86, "✦", "#FFB6D2"),
            (132, 162, "✦", "#FFC82C"),
            (395, 156, "♥", "#FF4D8D"),
            (260, 44, "🎀", "#FF4D8D"),
        ]):
            dy = math.sin(phase + idx * 1.2) * 8
            self.canvas.create_text(hx, base_y + dy, text=sym, fill=col, font=("Segoe UI", 14, "bold"))

        sprite_list = self.sprites.happy_frames if progress > 0.78 else self.sprites.wave_frames
        sprite = self.sprites.pick_frame(sprite_list, self.frame // 3)
        if sprite is not None:
            self.canvas.create_image(kitty_x, kitty_y, image=sprite)

        # App branding
        self.canvas.create_text(
            w / 2, 224,
            text=APP_NAME,
            fill=HK_PINK_DARK,
            font=("Segoe UI", 22, "bold"),
        )
        dots = "." * ((self.frame // 6) % 4)
        self.canvas.create_text(
            w / 2, 264,
            text=f"Hello Kitty Disk Cleaner — Đang chuẩn bị{dots}",
            fill=HK_MUTED,
            font=("Segoe UI", 10),
        )

        # Animated pink progress bar
        bar_x1, bar_y1, bar_x2, bar_y2 = 90, 290, w - 90, 306
        self.canvas.create_rectangle(bar_x1, bar_y1, bar_x2, bar_y2, fill=HK_SURFACE, outline=HK_BORDER, width=1.5)
        fill_w = bar_x1 + (bar_x2 - bar_x1) * progress
        if fill_w > bar_x1 + 2:
            self.canvas.create_rectangle(bar_x1 + 2, bar_y1 + 2, fill_w - 2, bar_y2 - 2, fill=HK_PINK, outline="")

        if self.frame < self.total_frames:
            self.frame += 1
            self.win.after(35, self._animate)
        else:
            self.win.destroy()
            self.on_finish()


class KittyOverlay:
    """Centered Hello Kitty waiting & celebration animation overlay inside the main window."""

    WIDTH = 470
    HEIGHT = 300

    def __init__(self, parent: tk.Misc, sprites: KittySpriteBank) -> None:
        self.parent = parent
        self.sprites = sprites
        self.frame_box = tk.Frame(parent, bg=HK_PINK, padx=3, pady=3)
        self.inner = tk.Frame(self.frame_box, bg=HK_BG)
        self.inner.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(
            self.inner,
            width=self.WIDTH,
            height=self.HEIGHT,
            bg=HK_CARD,
            highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.close_btn = ttk.Button(
            self.inner,
            text="Đóng ♥",
            style="Primary.TButton",
            command=self.hide,
        )

        self.mode: Optional[str] = None
        self.title_text = ""
        self.sub_text = ""
        self.pct = 0
        self._tick = 0
        self._particles: list = []
        self._anim_id: Optional[str] = None
        self._auto_close_id: Optional[str] = None

    def _cancel_timers(self) -> None:
        if self._anim_id is not None:
            try:
                self.canvas.after_cancel(self._anim_id)
            except Exception:
                pass
            self._anim_id = None
        if self._auto_close_id is not None:
            try:
                self.canvas.after_cancel(self._auto_close_id)
            except Exception:
                pass
            self._auto_close_id = None

    def show_waiting(self, title: str, subtitle: str, pct: int = 0) -> None:
        self._cancel_timers()
        self.mode = "waiting"
        self.title_text = title
        self.sub_text = subtitle
        self.pct = max(0, min(100, pct))
        self._tick = 0
        self._particles = []
        self.close_btn.pack_forget()
        self.frame_box.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        self.frame_box.lift()
        self._step_animation()

    def update_waiting(self, pct: int, subtitle: str) -> None:
        if self.mode != "waiting":
            return
        self.pct = max(0, min(100, pct))
        self.sub_text = subtitle

    def show_success(self, title: str, subtitle: str, auto_close_ms: Optional[int] = None) -> None:
        self._cancel_timers()
        self.mode = "success"
        self.title_text = title
        self.sub_text = subtitle
        self.pct = 100
        self._tick = 0
        self._particles = []
        rng = random.Random(42)
        cx, cy = self.WIDTH / 2, 118
        for _ in range(22):
            angle = rng.uniform(0, math.tau)
            speed = rng.uniform(2.2, 6.2)
            self._particles.append(
                {
                    "x": cx,
                    "y": cy,
                    "vx": math.cos(angle) * speed,
                    "vy": math.sin(angle) * speed - 2.6,
                    "sym": rng.choice(["♥", "✦", "🎀", "★"]),
                    "color": rng.choice([HK_PINK, "#FF85B3", HK_YELLOW, "#F472B6", "#FB7185"]),
                    "size": rng.randint(10, 16),
                }
            )
        self.close_btn.pack(pady=(0, 10))
        self.frame_box.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        self.frame_box.lift()
        self._step_animation()
        if auto_close_ms:
            self._auto_close_id = self.canvas.after(auto_close_ms, self.hide)

    def hide(self) -> None:
        self._cancel_timers()
        self.mode = None
        self.frame_box.place_forget()

    def _step_animation(self) -> None:
        if self.mode is None or not self.canvas.winfo_exists():
            return
        self.canvas.delete("all")
        w, h = self.WIDTH, self.HEIGHT
        phase = self._tick * 0.24
        self._tick += 1

        # Soft decorative pink corner ribbons
        self.canvas.create_rectangle(6, 6, w - 6, h - 6, fill=HK_CARD, outline=HK_PINK_SOFT, width=2)

        if self.mode == "waiting":
            # Realistic 3D Kitty hopping cheerfully while waiting
            bounce = abs(math.sin(phase * 1.3)) * 11
            cx = w / 2 + math.sin(phase * 0.65) * 18
            cy = 96 - bounce

            shadow_w = 40 - bounce * 0.7
            self.canvas.create_oval(cx - shadow_w, 158, cx + shadow_w, 167, fill="#FFD6E7", outline="")

            # Orbiting sparkles & hearts
            for idx, (sym, col) in enumerate([("♥", HK_PINK), ("✦", HK_YELLOW), ("🎀", "#FF85B3"), ("✦", HK_PINK)]):
                ang = phase * 0.9 + idx * (math.pi / 2)
                sx = w / 2 + math.cos(ang) * 98
                sy = 96 + math.sin(ang) * 44
                self.canvas.create_text(sx, sy, text=sym, fill=col, font=("Segoe UI", 13, "bold"))

            sprite = self.sprites.pick_frame(self.sprites.wave_frames, self._tick // 4)
            if sprite is not None:
                self.canvas.create_image(cx, cy, image=sprite)

            dots = "." * ((self._tick // 6) % 4)
            self.canvas.create_text(
                w / 2, 194,
                text=f"{self.title_text}{dots}",
                fill=HK_PINK_DARK,
                font=("Segoe UI", 13, "bold"),
            )
            self.canvas.create_text(
                w / 2, 222,
                text=self.sub_text,
                fill=HK_MUTED,
                font=("Segoe UI", 9),
                width=w - 50,
            )

            # Pink progress bar
            bx1, by1, bx2, by2 = 54, 250, w - 54, 268
            self.canvas.create_rectangle(bx1, by1, bx2, by2, fill=HK_SURFACE, outline=HK_BORDER, width=1.5)
            fill_w = bx1 + (bx2 - bx1) * (self.pct / 100.0)
            if fill_w > bx1 + 2:
                self.canvas.create_rectangle(bx1 + 2, by1 + 2, fill_w - 2, by2 - 2, fill=HK_PINK, outline="")
            self.canvas.create_text(w / 2, 281, text=f"{self.pct}%", fill=HK_MUTED, font=("Segoe UI", 8, "bold"))

        elif self.mode == "success":
            # Joyful jump decay
            jump = abs(math.sin(min(phase * 1.4, math.pi * 2.5))) * 15 * max(0.25, 1.0 - self._tick / 60.0)
            cx = w / 2
            cy = 96 - jump

            # Bursting & gently falling heart/star confetti
            for p in self._particles:
                p["x"] += p["vx"]
                p["y"] += p["vy"]
                p["vy"] += 0.14
                p["vx"] *= 0.985
                if 10 < p["x"] < w - 10 and 10 < p["y"] < h - 10:
                    self.canvas.create_text(
                        p["x"], p["y"],
                        text=p["sym"],
                        fill=p["color"],
                        font=("Segoe UI", p["size"], "bold"),
                    )

            self.canvas.create_oval(cx - 42, 158, cx + 42, 168, fill="#FFD6E7", outline="")
            sprite = self.sprites.pick_frame(self.sprites.happy_frames, self._tick // 4)
            if sprite is not None:
                self.canvas.create_image(cx, cy, image=sprite)

            self.canvas.create_text(
                w / 2, 194,
                text=self.title_text,
                fill=HK_PINK_DARK,
                font=("Segoe UI", 14, "bold"),
            )
            self.canvas.create_text(
                w / 2, 236,
                text=self.sub_text,
                fill=HK_TEXT,
                font=("Segoe UI", 10),
                width=w - 44,
                justify=tk.CENTER,
            )

        self._anim_id = self.canvas.after(33, self._step_animation)


class CleanScanApp:
    """Main Hello Kitty themed desktop window for clean by haidang."""

    def __init__(self, entry_script: str, show_splash: bool = True) -> None:
        _enable_dpi_awareness()
        self.entry_script = entry_script
        self.admin_mode = is_admin()
        self.items: List[ScanItem] = []
        self.items_by_id: Dict[str, ScanItem] = {}
        self.cancel_event = threading.Event()
        self.worker_running = False
        self.sort_col = "size"
        self.sort_reverse = True
        self._mascot_phase = 0.0
        self._mascot_tick = 0
        self._after_id: Optional[str] = None
        self.sound = SoundPlayer(enabled=True)

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.geometry("1160x730")
        self.root.minsize(960, 600)
        self.root.configure(bg=HK_BG)
        _apply_window_icon(self.root)
        self.sprites = KittySpriteBank(self.root)

        self.available_drives = get_fixed_drives()
        self.drive_var = tk.StringVar(value="Tất cả ổ đĩa")
        self.category_var = tk.StringVar(value="Tất cả")
        self.search_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="🎀 Nhấn 'Quét' để Hello Kitty kiểm tra toàn bộ ổ đĩa & app cũ nhé!")
        self.summary_var = tk.StringVar(value="Đã chọn: 0 mục (0 B)")
        self.disk_var = tk.StringVar(value="")
        self.sound_var = tk.StringVar(value="🔊 Âm thanh")

        self._setup_styles()
        self._build_layout()
        self._center_window(1160, 730)
        self._refresh_disk_label()
        self._animate_header_mascot()

        self.search_var.trace_add("write", lambda *_: self._refresh_tree())

        if show_splash:
            self.root.withdraw()
            HelloKittySplash(self.root, self.sprites, on_finish=self._reveal_main_window, sound=self.sound)

    def _center_window(self, w: int, h: int) -> None:
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _reveal_main_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background=HK_BG)
        style.configure("Card.TFrame", background=HK_SURFACE)
        style.configure("TLabel", background=HK_BG, foreground=HK_TEXT, font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=HK_BG, foreground=HK_PINK_DARK, font=("Segoe UI", 17, "bold"))
        style.configure("Muted.TLabel", background=HK_BG, foreground=HK_MUTED, font=("Segoe UI", 9))

        style.configure(
            "Primary.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(15, 7),
            background=HK_PINK,
            foreground="#FFFFFF",
            borderwidth=0,
        )
        style.map("Primary.TButton", background=[("active", HK_PINK_DARK), ("disabled", "#F3C6D7")])

        style.configure(
            "Danger.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(15, 7),
            background="#DB2777",
            foreground="#FFFFFF",
            borderwidth=0,
        )
        style.map("Danger.TButton", background=[("active", "#BE185D"), ("disabled", "#F3C6D7")])

        style.configure(
            "Tool.TButton",
            font=("Segoe UI", 9, "bold"),
            padding=(11, 6),
            background=HK_PINK_SOFT,
            foreground=HK_TEXT,
            borderwidth=1,
            bordercolor=HK_BORDER,
        )
        style.map("Tool.TButton", background=[("active", HK_PINK_HOVER)])

        style.configure(
            "TCombobox",
            fieldbackground=HK_CARD,
            background=HK_PINK_SOFT,
            foreground=HK_TEXT,
            arrowcolor=HK_PINK_DARK,
            bordercolor=HK_BORDER,
        )

        style.configure(
            "Treeview",
            background=HK_CARD,
            foreground=HK_TEXT,
            fieldbackground=HK_CARD,
            rowheight=29,
            font=("Segoe UI", 9),
            borderwidth=1,
            bordercolor=HK_BORDER,
        )
        style.configure(
            "Treeview.Heading",
            background="#FF6FA5",
            foreground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padding=(6, 6),
        )
        style.map("Treeview.Heading", background=[("active", HK_PINK)])
        style.map("Treeview", background=[("selected", HK_PINK)], foreground=[("selected", "#FFFFFF")])

        style.configure("TProgressbar", troughcolor=HK_SURFACE, background=HK_PINK, bordercolor=HK_BORDER, thickness=10)

    def _build_layout(self) -> None:
        # Top Header with live animated Hello Kitty mascot
        header = ttk.Frame(self.root, padding=(16, 10, 16, 6))
        header.pack(fill=tk.X)

        self.mascot_canvas = tk.Canvas(header, width=78, height=70, bg=HK_BG, highlightthickness=0)
        self.mascot_canvas.pack(side=tk.LEFT, padx=(0, 10))

        left_hdr = ttk.Frame(header)
        left_hdr.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(left_hdr, text=f"{APP_NAME}  🎀", style="Title.TLabel").pack(anchor=tk.W)
        ttk.Label(
            left_hdr,
            text="Trình dọn file rác & app cũ toàn máy — Chuyển an toàn vào Recycle Bin ♥",
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(2, 0))

        right_hdr = ttk.Frame(header)
        right_hdr.pack(side=tk.RIGHT)
        ttk.Label(right_hdr, textvariable=self.disk_var, style="TLabel").pack(side=tk.LEFT, padx=(0, 10))

        self.sound_btn = ttk.Button(
            right_hdr,
            textvariable=self.sound_var,
            style="Tool.TButton",
            command=self._toggle_sound,
        )
        self.sound_btn.pack(side=tk.LEFT, padx=(0, 8))

        admin_text = "🎀 Quyền: Administrator" if self.admin_mode else "Quyền: User thường"
        admin_fg = "#047857" if self.admin_mode else "#B45309"
        admin_bg = "#D1FAE5" if self.admin_mode else "#FEF3C7"
        tk.Label(
            right_hdr,
            text=admin_text,
            bg=admin_bg,
            fg=admin_fg,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
        ).pack(side=tk.LEFT, padx=(0, 8))

        if not self.admin_mode:
            self.admin_btn = ttk.Button(
                right_hdr,
                text="Chạy quyền Admin",
                style="Tool.TButton",
                command=self._on_elevate,
            )
            self.admin_btn.pack(side=tk.LEFT)

        # Toolbar Row 1: Drive selector, Scan & Filter
        toolbar = ttk.Frame(self.root, padding=(16, 6, 16, 4))
        toolbar.pack(fill=tk.X)

        self.scan_btn = ttk.Button(toolbar, text="🎀 Quét", style="Primary.TButton", command=self._start_scan)
        self.scan_btn.pack(side=tk.LEFT, padx=(0, 6))

        drive_values = ["Tất cả ổ đĩa"] + [f"Ổ {d}" for d in self.available_drives]
        drive_box = ttk.Combobox(
            toolbar,
            textvariable=self.drive_var,
            values=drive_values,
            state="readonly",
            width=14,
        )
        drive_box.pack(side=tk.LEFT, padx=(0, 6))
        drive_box.bind("<<ComboboxSelected>>", lambda *_: self._refresh_disk_label())

        self.stop_btn = ttk.Button(toolbar, text="Dừng", style="Tool.TButton", command=self._stop_scan, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(toolbar, text="Lọc:").pack(side=tk.LEFT, padx=(0, 6))
        cat_box = ttk.Combobox(
            toolbar,
            textvariable=self.category_var,
            values=("Tất cả",) + ALL_CATEGORIES,
            state="readonly",
            width=22,
        )
        cat_box.pack(side=tk.LEFT, padx=(0, 10))
        cat_box.bind("<<ComboboxSelected>>", lambda *_: self._refresh_tree())

        ttk.Label(toolbar, text="Tìm:").pack(side=tk.LEFT, padx=(0, 6))
        search_entry = tk.Entry(
            toolbar,
            textvariable=self.search_var,
            bg=HK_CARD,
            fg=HK_TEXT,
            insertbackground=HK_PINK_DARK,
            highlightthickness=1,
            highlightbackground=HK_BORDER,
            highlightcolor=HK_PINK,
            relief=tk.FLAT,
            font=("Segoe UI", 10),
            width=20,
        )
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)

        # Toolbar Row 2: Selection & Clean CTA
        action_bar = ttk.Frame(self.root, padding=(16, 2, 16, 8))
        action_bar.pack(fill=tk.X)

        ttk.Button(action_bar, text="Chọn tất cả", style="Tool.TButton", command=self._select_all).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_bar, text="Chọn mục an toàn", style="Tool.TButton", command=self._select_safe).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_bar, text="Bỏ chọn hết", style="Tool.TButton", command=self._deselect_all).pack(side=tk.LEFT)

        self.clean_btn = ttk.Button(
            action_bar,
            text="🗑 Xóa vào Recycle Bin",
            style="Danger.TButton",
            command=self._start_clean,
            state=tk.DISABLED,
        )
        self.clean_btn.pack(side=tk.RIGHT)

        # Treeview Table inside a soft pink border frame
        self.table_outer = tk.Frame(self.root, bg=HK_BORDER, padx=1, pady=1)
        self.table_outer.pack(fill=tk.BOTH, expand=True, padx=16, pady=(2, 8))
        table_frame = tk.Frame(self.table_outer, bg=HK_CARD)
        table_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("check", "name", "category", "size", "risk", "perm", "detail")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("check", text="Chọn")
        self.tree.heading("name", text="Tên mục", command=lambda: self._sort_by("name"))
        self.tree.heading("category", text="Phân loại", command=lambda: self._sort_by("category"))
        self.tree.heading("size", text="Dung lượng", command=lambda: self._sort_by("size"))
        self.tree.heading("risk", text="Mức độ", command=lambda: self._sort_by("risk"))
        self.tree.heading("perm", text="Quyền", command=lambda: self._sort_by("perm"))
        self.tree.heading("detail", text="Đường dẫn & Lý do")

        self.tree.column("check", width=54, anchor=tk.CENTER, stretch=False)
        self.tree.column("name", width=210, anchor=tk.W, stretch=False)
        self.tree.column("category", width=165, anchor=tk.W, stretch=False)
        self.tree.column("size", width=95, anchor=tk.E, stretch=False)
        self.tree.column("risk", width=85, anchor=tk.CENTER, stretch=False)
        self.tree.column("perm", width=90, anchor=tk.CENTER, stretch=False)
        self.tree.column("detail", width=420, anchor=tk.W, stretch=True)

        self.tree.tag_configure("safe", background="#FFFFFF", foreground=HK_TEXT)
        self.tree.tag_configure("safe_alt", background="#FFF6FA", foreground=HK_TEXT)
        self.tree.tag_configure("review", background="#FFFBEB", foreground="#92400E")
        self.tree.tag_configure("admin_locked", background="#FDF2F8", foreground=HK_MUTED)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_space_toggle)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-3>", self._on_right_click)

        # Context Menu
        self.ctx_menu = tk.Menu(self.root, tearoff=0, bg=HK_CARD, fg=HK_TEXT, activebackground=HK_PINK, activeforeground="#FFFFFF")
        self.ctx_menu.add_command(label="Chọn / Bỏ chọn", command=self._toggle_selected_row)
        self.ctx_menu.add_command(label="Mở vị trí trong Explorer", command=self._open_selected_in_explorer)
        self.ctx_menu.add_command(label="Sao chép đường dẫn", command=self._copy_selected_path)
        self.ctx_menu.add_command(label="Xem chi tiết", command=self._show_selected_details)

        # Bottom Bar
        bottom = ttk.Frame(self.root, padding=(16, 4, 16, 12))
        bottom.pack(fill=tk.X)

        self.progress = ttk.Progressbar(bottom, mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X, pady=(0, 8))

        status_row = ttk.Frame(bottom)
        status_row.pack(fill=tk.X)
        ttk.Label(status_row, textvariable=self.status_var, style="Muted.TLabel").pack(side=tk.LEFT)
        ttk.Label(status_row, textvariable=self.summary_var, style="TLabel").pack(side=tk.RIGHT)

        self.overlay = KittyOverlay(self.table_outer, self.sprites)

    def _toggle_sound(self) -> None:
        self.sound.enabled = not self.sound.enabled
        if self.sound.enabled:
            self.sound_var.set("🔊 Âm thanh")
            self.sound.play("kitty_startup.wav")
        else:
            self.sound_var.set("🔇 Tắt tiếng")
            self.sound.stop()

    def _animate_header_mascot(self) -> None:
        if not self.mascot_canvas.winfo_exists():
            return
        self.mascot_canvas.delete("all")
        speed = 0.35 if self.worker_running else 0.14
        self._mascot_phase += speed
        self._mascot_tick += 1

        bob = math.sin(self._mascot_phase) * 2.2
        sprite = self.sprites.pick_frame(self.sprites.header_frames, self._mascot_tick // 3)
        if sprite is not None:
            self.mascot_canvas.create_image(39, 35 + bob, image=sprite)

        if self.worker_running:
            spark_y = 12 + math.sin(self._mascot_phase * 2) * 3
            self.mascot_canvas.create_text(10, spark_y, text="♥", fill=HK_PINK, font=("Segoe UI", 10, "bold"))
            self.mascot_canvas.create_text(68, 14 - bob, text="✦", fill=HK_YELLOW, font=("Segoe UI", 10, "bold"))

        self._after_id = self.root.after(75, self._animate_header_mascot)

    def _selected_drives(self) -> List[str]:
        val = self.drive_var.get()
        if val == "Tất cả ổ đĩa":
            return list(self.available_drives)
        chosen = val.removeprefix("Ổ ").strip()
        if chosen in self.available_drives:
            return [chosen]
        return list(self.available_drives)

    def _refresh_disk_label(self) -> None:
        drives = self._selected_drives()
        parts = []
        for drv in drives:
            try:
                usage = shutil.disk_usage(drv)
                label = drv.rstrip("\\")
                parts.append(f"{label} trống {format_size(usage.free)}")
            except OSError:
                continue
        self.disk_var.set(" | ".join(parts))

    def _on_elevate(self) -> None:
        if self.worker_running:
            messagebox.showinfo(APP_NAME, "Vui lòng đợi tác vụ hiện tại xong trước khi khởi động lại quyền Admin.")
            return
        if relaunch_as_admin(self.entry_script):
            self.root.destroy()
        else:
            messagebox.showwarning(APP_NAME, "Không thể mở quyền Administrator (bạn đã hủy hộp thoại UAC).")

    def _set_busy(self, busy: bool) -> None:
        self.worker_running = busy
        self.scan_btn.configure(state=tk.DISABLED if busy else tk.NORMAL)
        self.stop_btn.configure(state=tk.NORMAL if busy else tk.DISABLED)
        if busy:
            self.clean_btn.configure(state=tk.DISABLED)
        else:
            self._update_summary()

    def _start_scan(self) -> None:
        if self.worker_running:
            return
        drives = self._selected_drives()
        target_label = "toàn bộ ổ đĩa" if len(drives) > 1 else f"ổ {drives[0]}"
        self.cancel_event.clear()
        self.progress["value"] = 0
        self._set_busy(True)
        self.status_var.set(f"🎀 Hello Kitty đang quét {target_label}...")
        self.overlay.show_waiting(f"Hello Kitty đang quét {target_label}", "Đang kiểm tra các ứng dụng đang cài...", pct=5)

        def worker() -> None:
            scanner = CleanScanner(drives=drives)
            found = scanner.scan(
                progress_cb=lambda pct, msg: self.root.after(0, self._on_scan_progress, pct, msg),
                cancel_event=self.cancel_event,
            )
            self.root.after(0, self._on_scan_done, found, target_label)

        threading.Thread(target=worker, daemon=True).start()

    def _stop_scan(self) -> None:
        self.cancel_event.set()
        self.status_var.set("Đang dừng quét...")
        self.overlay.update_waiting(int(self.progress["value"]), "Đang dừng quét...")

    def _on_scan_progress(self, pct: int, msg: str) -> None:
        self.progress["value"] = pct
        self.status_var.set(msg)
        self.overlay.update_waiting(pct, msg)

    def _on_scan_done(self, found: List[ScanItem], target_label: str = "ổ đĩa") -> None:
        was_cancelled = self.cancel_event.is_set()
        self.items = found
        self.items_by_id = {it.item_id: it for it in found}
        self._refresh_tree()
        self._set_busy(False)
        self._refresh_disk_label()
        total_all = sum(it.size_bytes for it in found)
        safe_all = sum(it.size_bytes for it in found if it.checked)
        if was_cancelled:
            self.overlay.hide()
            self.status_var.set(f"Đã dừng quét: hiển thị {len(found)} mục đã tìm thấy.")
        else:
            self.status_var.set(f"🎀 Hoàn tất quét {target_label}: tìm thấy {len(found)} mục (tổng {format_size(total_all)}).")
            self.sound.play("kitty_success.wav")
            self.overlay.show_success(
                f"🎀 Quét {target_label} hoàn tất!",
                f"Tìm thấy {len(found)} mục ({format_size(total_all)})\n"
                f"Đã tự chọn an toàn: {format_size(safe_all)}",
                auto_close_ms=2200,
            )

    def _sort_by(self, col: str) -> None:
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = col == "size"

        key_map = {
            "name": lambda it: it.name.lower(),
            "category": lambda it: it.category.lower(),
            "size": lambda it: it.size_bytes,
            "risk": lambda it: it.risk,
            "perm": lambda it: 1 if it.needs_admin else 0,
        }
        self.items.sort(key=key_map.get(col, lambda it: it.size_bytes), reverse=self.sort_reverse)
        self._refresh_tree()

    def _filtered_items(self) -> List[ScanItem]:
        cat = self.category_var.get()
        q = self.search_var.get().strip().lower()
        out = []
        for it in self.items:
            if cat != "Tất cả" and it.category != cat:
                continue
            if q and q not in it.name.lower() and q not in it.path.lower() and q not in it.reason.lower():
                continue
            out.append(it)
        return out

    def _refresh_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for idx, it in enumerate(self._filtered_items()):
            mark = "☑" if it.checked else "☐"
            perm_text = "Cần Admin" if it.needs_admin else "User"
            detail = f"{it.path}  —  {it.reason}"
            if it.needs_admin:
                tag = "admin_locked"
            elif it.risk == RISK_SAFE:
                tag = "safe" if idx % 2 == 0 else "safe_alt"
            else:
                tag = "review"
            self.tree.insert(
                "",
                tk.END,
                iid=it.item_id,
                values=(mark, it.name, it.category, it.size_display, it.risk, perm_text, detail),
                tags=(tag,),
            )
        self._update_summary()

    def _update_summary(self) -> None:
        selected = [it for it in self.items if it.checked]
        total_bytes = sum(it.size_bytes for it in selected)
        admin_selected = sum(1 for it in selected if it.needs_admin)
        suffix = f" ({admin_selected} mục cần Admin)" if admin_selected else ""
        self.summary_var.set(f"Đã chọn: {len(selected)} mục ({format_size(total_bytes)}){suffix}")
        if not self.worker_running:
            self.clean_btn.configure(state=tk.NORMAL if selected else tk.DISABLED)

    def _toggle_item(self, item_id: str) -> None:
        it = self.items_by_id.get(item_id)
        if not it:
            return
        it.checked = not it.checked
        mark = "☑" if it.checked else "☐"
        self.tree.set(item_id, "check", mark)
        self._update_summary()

    def _on_tree_click(self, event: tk.Event) -> None:
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if row and col == "#1":
            self._toggle_item(row)

    def _on_space_toggle(self, _event: tk.Event) -> None:
        self._toggle_selected_row()

    def _toggle_selected_row(self) -> None:
        sel = self.tree.selection()
        if sel:
            self._toggle_item(sel[0])

    def _on_double_click(self, _event: tk.Event) -> None:
        self._show_selected_details()

    def _on_right_click(self, event: tk.Event) -> None:
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
            self.ctx_menu.tk_popup(event.x_root, event.y_root)

    def _get_selected_item(self) -> Optional[ScanItem]:
        sel = self.tree.selection()
        if not sel:
            return None
        return self.items_by_id.get(sel[0])

    def _open_selected_in_explorer(self) -> None:
        it = self._get_selected_item()
        if it:
            open_in_explorer(it.path)

    def _copy_selected_path(self) -> None:
        it = self._get_selected_item()
        if it:
            self.root.clipboard_clear()
            self.root.clipboard_append(it.path)
            self.status_var.set(f"Đã sao chép: {it.path}")

    def _show_selected_details(self) -> None:
        it = self._get_selected_item()
        if not it:
            return
        messagebox.showinfo(
            f"{APP_NAME} — {it.name}",
            f"Phân loại: {it.category}\n"
            f"Mức độ: {it.risk}\n"
            f"Dung lượng: {it.size_display} ({it.file_count} file)\n"
            f"Quyền cần thiết: {'Administrator' if it.needs_admin else 'User thường'}\n"
            f"Đường dẫn: {it.path}\n\n"
            f"Lý do: {it.reason}",
        )

    def _select_all(self) -> None:
        visible_ids = {it.item_id for it in self._filtered_items()}
        for it in self.items:
            if it.item_id in visible_ids:
                it.checked = True
        self._refresh_tree()

    def _select_safe(self) -> None:
        for it in self.items:
            it.checked = (it.risk == RISK_SAFE) and (not it.needs_admin or self.admin_mode)
        self._refresh_tree()

    def _deselect_all(self) -> None:
        for it in self.items:
            it.checked = False
        self._refresh_tree()

    def _start_clean(self) -> None:
        if self.worker_running:
            return
        selected = [it for it in self.items if it.checked]
        if not selected:
            return

        need_admin_count = sum(1 for it in selected if it.needs_admin)
        review_count = sum(1 for it in selected if it.risk != RISK_SAFE)
        total_size = sum(it.size_bytes for it in selected)
        extra_warn = ""
        if review_count:
            extra_warn += (
                f"\n\nCảnh báo: có {review_count} mục mức 'Cân nhắc' "
                "(ví dụ firmware .ipsw / cache lớn). Hãy chắc chắn bạn không cần giữ lại trước khi xóa."
            )
        if need_admin_count and not self.admin_mode:
            extra_warn += (
                f"\n\nLưu ý: có {need_admin_count} mục cần quyền Administrator. "
                "Các mục bị chặn sẽ được giữ nguyên và báo lại (bạn có thể bấm 'Chạy quyền Admin' ở góc trên)."
            )

        ok = messagebox.askyesno(
            f"{APP_NAME} — Xác nhận xóa vào Recycle Bin",
            f"Chuyển {len(selected)} mục đã chọn ({format_size(total_size)}) vào Recycle Bin?{extra_warn}",
        )
        if not ok:
            return

        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("🎀 Đang chuyển vào Recycle Bin...")
        self.overlay.show_waiting("Đang dọn rác vào Recycle Bin", f"Chuẩn bị chuyển {len(selected)} mục...", pct=0)

        def worker() -> None:
            recycled_bytes = 0
            recycled_items = 0
            skipped_items = 0
            admin_blocked = 0
            removed_ids = set()

            total = len(selected)
            for idx, it in enumerate(selected, start=1):
                pct = int((idx / total) * 100)
                self.root.after(0, self._on_scan_progress, pct, f"Đang chuyển ({idx}/{total}): {it.name}")
                res = send_path_to_recycle_bin(it.path, children_only=it.children_only)
                recycled_bytes += res["recycled_bytes"]
                if res["recycled_count"] > 0 and res["skipped_count"] == 0:
                    recycled_items += 1
                    removed_ids.add(it.item_id)
                elif res["recycled_count"] > 0:
                    recycled_items += 1
                    it.size_bytes = res["skipped_bytes"]
                    it.checked = False
                else:
                    skipped_items += 1
                    if 120 in res["error_codes"] or 5 in res["error_codes"]:
                        admin_blocked += 1

            self.root.after(
                0,
                self._on_clean_done,
                recycled_bytes,
                recycled_items,
                skipped_items,
                admin_blocked,
                removed_ids,
            )

        threading.Thread(target=worker, daemon=True).start()

    def _on_clean_done(
        self,
        recycled_bytes: int,
        recycled_items: int,
        skipped_items: int,
        admin_blocked: int,
        removed_ids: set,
    ) -> None:
        self.items = [it for it in self.items if it.item_id not in removed_ids]
        self.items_by_id = {it.item_id: it for it in self.items}
        self._refresh_tree()
        self._set_busy(False)
        self._refresh_disk_label()

        msg = (
            f"Đã chuyển vào Recycle Bin: {format_size(recycled_bytes)} ({recycled_items} mục)\n"
            f"Bỏ qua (đang mở hoặc thiếu quyền): {skipped_items} mục"
        )
        if admin_blocked and not self.admin_mode:
            msg += f"\n(Có {admin_blocked} mục cần bấm 'Chạy quyền Admin')"
        self.status_var.set(f"🎀 Đã dọn {format_size(recycled_bytes)} vào Recycle Bin.")
        self.sound.play("kitty_success.wav")
        self.overlay.show_success("🎀 Dọn rác thành công!", msg)

    def run(self) -> None:
        self.root.mainloop()

