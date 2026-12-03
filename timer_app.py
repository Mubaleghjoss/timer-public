import tkinter as tk
import tkinter.font as tkFont
import tkinter.messagebox as messagebox
import threading
import time
import ctypes
import sys
import json
import re
from pathlib import Path

import timer_updater


def resource_path(name):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return str(base / name)


ICON_PATH = resource_path("timer.ico")

# Warna kunci ini dibuat transparan oleh Windows pada mode compact & view.
TRANSPARENT_KEY = "#292D3B"

# Palet warna UI modern & kontras tinggi
BG_DARK = "#161922"
PANEL_DARK = "#202532"
PANEL_LIGHT = "#2D3447"
PANEL_HOVER = "#3A435B"
BORDER_COLOR = "#404B66"
BLUE = "#5885ED"
BLUE_HOVER = "#7099F8"
GREEN = "#22C55E"
GREEN_HOVER = "#4ADE80"
AMBER = "#F59E0B"
RED = "#EF4444"
RED_SOFT = "#F87171"
TEXT_LIGHT = "#F2F5FF"
TEXT_MUTED = "#9DAAC6"
TEXT_DARK = "#10131A"


def screen_color(x, y):
    """Ambil warna pixel layar di bawah/sekitar timer pada Windows."""
    if sys.platform != "win32":
        return (45, 45, 55)
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        color = ctypes.windll.gdi32.GetPixel(hdc, max(0, int(x)), max(0, int(y)))
        ctypes.windll.user32.ReleaseDC(0, hdc)
        if color == -1:
            return (45, 45, 55)
        return (color & 255, (color >> 8) & 255, (color >> 16) & 255)
    except Exception:
        return (45, 45, 55)


def parse_time_input(raw_value):
    """Parse input waktu fleksibel:
    - '15:00' atau '5:30' -> menit:detik
    - '1:05:30' -> jam:menit:detik
    - '5m' / '5 m' / '5menit' -> 5 menit
    - '90s' / '90d' -> 90 detik
    - '1h' / '1j' -> 1 jam
    - '90' (angka saja) -> 90 detik (kompatibel dengan perilaku lama)
    Mengembalikan total detik (>= 0), atau None jika tidak valid.
    """
    val = (raw_value or "").strip().lower()
    if not val:
        return None

    # Format jam/menit/detik dengan akhiran huruf
    m_unit = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(h|jam|j|m|min|menit|s|sec|detik|d)", val)
    if m_unit:
        num = float(m_unit.group(1).replace(",", "."))
        unit = m_unit.group(2)
        if unit in ("h", "jam", "j"):
            return max(0, int(round(num * 3600)))
        if unit in ("m", "min", "menit"):
            return max(0, int(round(num * 60)))
        return max(0, int(round(num)))

    # Format colon MM:SS atau HH:MM:SS
    if ":" in val:
        parts = [p.strip() for p in val.split(":")]
        if any(not re.fullmatch(r"\d*", p) for p in parts):
            return None
        if len(parts) == 2:
            m = int(parts[0] or 0)
            s = int(parts[1] or 0)
            return max(0, m) * 60 + max(0, s)
        if len(parts) == 3:
            h = int(parts[0] or 0)
            m = int(parts[1] or 0)
            s = int(parts[2] or 0)
            return max(0, h) * 3600 + max(0, m) * 60 + max(0, s)
        return None

    # Angka murni -> detik
    if re.fullmatch(r"\d+", val):
        return max(0, int(val))

    return None


DEFAULT_SAVED_TIMERS = [
    {"name": "Fokus Pomodoro", "seconds": 25 * 60},
    {"name": "Istirahat", "seconds": 5 * 60},
    {"name": "Presentasi", "seconds": 15 * 60},
    {"name": "Kuis Cepat", "seconds": 10 * 60},
]


class TimerApp(tk.Tk):
    """Aplikasi Timer Windows:
    - Mode Compact: Kartu kontrol ringkas (Move, Resize, Edit Judul & Waktu, Preset Cepat, Progress Bar)
    - Mode View: Tampilan bersih HANYA teks pengingat dan timer berjalan,
                mudah diedit langsung teks & angkanya, mudah digeser & diubah ukurannya
    - Mode Editor / Fullscreen: Panel edit durasi lengkap (jendela nyaman atau F11 fullscreen)
    """

    def __init__(self):
        super().__init__()
        self.title("Timer saya")
        self._set_app_icon()

        self._config_file = self._get_config_path()
        self.default_duration = 10 * 60
        self.compact_width = 290
        self.compact_height = 132
        self.view_font_size = 13
        self.saved_pos = None
        self.saved_title = "Timer saya"
        self.saved_timers = [dict(item) for item in DEFAULT_SAVED_TIMERS]
        self._load_config()

        self.geometry(f"{self.compact_width}x{self.compact_height}")
        self.minsize(120, 48)
        self.configure(bg=TRANSPARENT_KEY)
        self.attributes("-topmost", True)

        self.remaining = self.default_duration
        self.session_total = self.default_duration
        self.running = False
        self.finished = False
        self.end_time = None
        self.compact = True
        self.view_mode = False
        self.fullscreen_editor = False
        self.normal_geometry = "540x560"

        self._drag_start = None
        self._scaling = False
        self._editing_compact_time = False
        self._editing_view_time = False
        self._save_geom_job = None
        self._flash_state = False

        self.transparent_var = tk.BooleanVar(value=True)
        self.always_var = tk.BooleanVar(value=True)
        self.text_mode = "auto"
        self.title_var = tk.StringVar(value=self.saved_title)
        self.title(self.saved_title)

        self._build_menu()
        self._build_preset_menu()
        self._build_ui()
        self._bind_events()

        self._apply_transparency(True)
        self._set_compact(True)
        self._restore_window_position()
        self._refresh()
        self.after(4000, lambda: self._check_update(silent=True))

    def _set_app_icon(self):
        if Path(ICON_PATH).exists():
            try:
                self.iconbitmap(ICON_PATH)
            except Exception:
                pass

    def _get_config_path(self):
        try:
            if getattr(sys, "frozen", False):
                base = Path(sys.executable).parent
            else:
                base = Path(__file__).parent
            return base / "timer_config.json"
        except Exception:
            return Path.home() / "timer_config.json"

    def _load_config(self):
        self.default_duration = 10 * 60
        try:
            if self._config_file and self._config_file.is_file():
                with open(self._config_file, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        data = json.loads(content)
                        if isinstance(data, dict):
                            if "default_duration_seconds" in data:
                                self.default_duration = max(1, int(data["default_duration_seconds"]))
                            elif "default_minutes" in data:
                                m = max(0, int(data.get("default_minutes", 10)))
                                s = min(59, max(0, int(data.get("default_seconds", 0))))
                                dur = m * 60 + s
                                if dur > 0:
                                    self.default_duration = dur
                            if "compact_width" in data:
                                self.compact_width = max(200, min(800, int(data["compact_width"])))
                                self.compact_height = max(96, min(400, int(self.compact_width * 0.45)))
                            if "view_font_size" in data:
                                self.view_font_size = max(9, min(48, int(data["view_font_size"])))
                            if "last_title" in data and str(data["last_title"]).strip():
                                self.saved_title = str(data["last_title"]).strip()
                            if "window_x" in data and "window_y" in data:
                                self.saved_pos = (int(data["window_x"]), int(data["window_y"]))
                            if isinstance(data.get("saved_timers"), list):
                                loaded = []
                                for item in data["saved_timers"]:
                                    if isinstance(item, dict) and str(item.get("name", "")).strip():
                                        secs = max(1, int(item.get("seconds", 60)))
                                        loaded.append({"name": str(item["name"]).strip(), "seconds": secs})
                                self.saved_timers = loaded
        except Exception:
            self.default_duration = 10 * 60

    def _save_config(self):
        try:
            m, s = divmod(self.default_duration, 60)
            data = {
                "default_duration_seconds": self.default_duration,
                "default_minutes": m,
                "default_seconds": s,
                "compact_width": self.compact_width,
                "view_font_size": self.view_font_size,
                "last_title": self.title_var.get().strip() or "Timer saya",
                "saved_timers": self.saved_timers,
            }
            if self.compact or self.view_mode:
                data["window_x"] = self.winfo_x()
                data["window_y"] = self.winfo_y()
            elif self.saved_pos:
                data["window_x"], data["window_y"] = self.saved_pos

            with open(self._config_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass

    def _schedule_save_config(self):
        if self._save_geom_job is not None:
            try:
                self.after_cancel(self._save_geom_job)
            except Exception:
                pass
        self._save_geom_job = self.after(500, self._save_config)

    def _restore_window_position(self):
        if not self.saved_pos:
            return
        x, y = self.saved_pos
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        if 0 <= x <= sw - 80 and 0 <= y <= sh - 50:
            self.geometry(f"+{x}+{y}")

    def _add_hover(self, widget, normal_bg, hover_bg):
        widget._normal_bg = normal_bg
        widget._hover_bg = hover_bg
        widget.bind("<Enter>", lambda e: widget.config(bg=widget._hover_bg), add="+")
        widget.bind("<Leave>", lambda e: widget.config(bg=widget._normal_bg), add="+")

    def _show_default_feedback(self, msg):
        if hasattr(self, "lbl_default_status") and self.lbl_default_status:
            self.lbl_default_status.config(text=msg)
            self.after(3000, lambda: self.lbl_default_status.config(text="") if hasattr(self, "lbl_default_status") else None)
        if hasattr(self, "lbl_info") and self.lbl_info:
            self.lbl_info.config(text=msg, fg=GREEN_HOVER)
            self.after(2500, self._restore_info_label)

    def _restore_info_label(self):
        if not hasattr(self, "lbl_info"):
            return
        if self.finished:
            self.lbl_info.config(text="⏰ Waktu Habis! Klik Reset / Spasi", fg=RED_SOFT)
        else:
            self.lbl_info.config(text="Klik angka utk edit  •  Spasi: Mulai", fg=TEXT_MUTED)

    def _set_default_duration(self, seconds, feedback=False):
        self.default_duration = max(1, int(seconds))
        self._save_config()
        m, s = divmod(self.default_duration, 60)
        if hasattr(self, "min_var"):
            self.min_var.set(str(m))
        if hasattr(self, "sec_var"):
            self.sec_var.set(f"{s:02d}")
        if not self.running:
            self.remaining = self.default_duration
            self.session_total = self.default_duration
            self.finished = False
            self._refresh()
        if feedback:
            self._show_default_feedback(f"✓ Default diset ke {m:02d}:{s:02d}")

    def _set_current_timer_as_default(self):
        dur = self._current_remaining()
        if dur <= 0:
            dur = 10 * 60
        self._set_default_duration(dur, feedback=True)

    def _set_current_as_default(self):
        try:
            m = max(0, int(self.min_var.get()))
            s = min(59, max(0, int(self.sec_var.get())))
            dur = m * 60 + s
            if dur <= 0:
                dur = 10 * 60
        except Exception:
            dur = self.remaining if self.remaining > 0 else 10 * 60
        self._set_default_duration(dur, feedback=True)

    def _build_menu(self):
        self.menu = tk.Menu(self, tearoff=False, bg=PANEL_DARK, fg=TEXT_LIGHT,
                            activebackground=BLUE, activeforeground=TEXT_LIGHT)
        self.menu.add_command(label="Beralih Mode View / Normal (V)", command=self._toggle_view_mode)
        self.menu.add_command(label="Buka Panel Edit Durasi (E)", command=lambda: self._open_editor(fullscreen=False))
        self.menu.add_command(label="Buka Layar Penuh (F11)", command=lambda: self._open_editor(fullscreen=True))
        self.menu.add_separator()
        self.menu.add_command(label="Mulai / Jeda (Spasi)", command=self._toggle)
        self.menu.add_command(label="Reset (R)", command=self._reset)
        self.menu.add_separator()
        self.menu.add_command(label="Perbesar jendela (Ctrl + / Scroll Up)", command=lambda: self._scale_step(20))
        self.menu.add_command(label="Perkecil jendela (Ctrl - / Scroll Down)", command=lambda: self._scale_step(-20))
        self.menu.add_separator()
        self.menu.add_command(label="Tambah 1 menit (+)", command=lambda: self._add_time(60))
        self.menu.add_command(label="Kurangi 1 menit (-)", command=lambda: self._add_time(-60))
        self.menu.add_command(label="Tambah 30 detik", command=lambda: self._add_time(30))
        self.menu.add_command(label="Kurangi 30 detik", command=lambda: self._add_time(-30))
        self.menu.add_command(label="Atur waktu...", command=self._show_set_time)
        self.menu.add_separator()
        self.menu.add_command(label="Set default 10 menit (10:00)", command=lambda: self._set_default_duration(10 * 60, feedback=True))
        self.menu.add_command(label="Jadikan waktu saat ini sebagai default", command=self._set_current_timer_as_default)
        self.menu.add_checkbutton(label="Selalu di atas (Always on Top)", variable=self.always_var,
                                  command=self._toggle_topmost)
        self.menu.add_checkbutton(label="Background transparan (Mode View)", variable=self.transparent_var,
                                  command=self._toggle_transparent)
        self.menu.add_separator()
        self.menu.add_command(label="Warna teks Mode View: otomatis", command=lambda: self._set_text_mode("auto"))
        self.menu.add_command(label="Warna teks Mode View: putih terang", command=lambda: self._set_text_mode("light"))
        self.menu.add_command(label="Warna teks Mode View: hitam gelap", command=lambda: self._set_text_mode("dark"))
        self.menu.add_separator()
        self.menu.add_command(
            label=f"Cek Update Aplikasi (v{timer_updater.APP_VERSION})...",
            command=lambda: self._check_update(silent=False),
        )
        self.menu.add_command(label="Keluar", command=self._quit_app)

    def _build_preset_menu(self):
        self.preset_menu = tk.Menu(self, tearoff=False, bg=PANEL_DARK, fg=TEXT_LIGHT,
                                   activebackground=BLUE, activeforeground=TEXT_LIGHT)
        self._rebuild_preset_menu()

    def _rebuild_preset_menu(self):
        self.preset_menu.delete(0, tk.END)
        if self.saved_timers:
            for item in self.saved_timers:
                name = item["name"]
                secs = item["seconds"]
                m, s = divmod(secs, 60)
                self.preset_menu.add_command(
                    label=f"★ {name}  ({m:02d}:{s:02d})",
                    command=lambda n=name, sec=secs: self._apply_saved_timer(n, sec),
                )
            self.preset_menu.add_separator()

        for label, secs in (
            ("1 menit (01:00)", 60),
            ("3 menit (03:00)", 180),
            ("5 menit (05:00)", 300),
            ("10 menit (10:00)", 600),
            ("15 menit (15:00)", 900),
            ("25 menit — Pomodoro", 1500),
            ("45 menit (45:00)", 2700),
        ):
            self.preset_menu.add_command(label=label, command=lambda s=secs: self._apply_preset(s))
        self.preset_menu.add_separator()
        self.preset_menu.add_command(label="➕ Simpan Timer Ini ke Daftar", command=self._save_current_to_list)
        self.preset_menu.add_command(label="📋 Kelola Daftar Timer...", command=lambda: self._open_editor(fullscreen=False))

    def _apply_saved_timer(self, name, seconds):
        self.saved_title = name
        self.title_var.set(name)
        self.title(name)
        self._apply_preset(seconds)
        if self.view_mode:
            self._adjust_view_geometry()
        self._schedule_save_config()

    def _save_current_to_list(self):
        name = self.title_var.get().strip() or "Timer saya"
        if not self.compact and not self.view_mode:
            try:
                m = max(0, int(self.min_var.get()))
                s = min(59, max(0, int(self.sec_var.get())))
                secs = m * 60 + s
            except Exception:
                secs = self._current_remaining()
        else:
            secs = self._current_remaining()
        if secs <= 0:
            secs = self.default_duration

        updated = False
        for item in self.saved_timers:
            if item["name"].lower() == name.lower():
                item["name"] = name
                item["seconds"] = secs
                updated = True
                break
        if not updated:
            self.saved_timers.append({"name": name, "seconds": secs})

        self._rebuild_preset_menu()
        self._refresh_saved_listbox()
        self._save_config()
        m, s = divmod(secs, 60)
        self._show_default_feedback(f"✓ '{name}' ({m:02d}:{s:02d}) disimpan ke daftar")

    def _refresh_saved_listbox(self):
        if not hasattr(self, "saved_listbox"):
            return
        self.saved_listbox.delete(0, tk.END)
        for item in self.saved_timers:
            m, s = divmod(item["seconds"], 60)
            self.saved_listbox.insert(tk.END, f"  {item['name']}  —  {m:02d}:{s:02d}")

    def _use_selected_saved_timer(self, event=None):
        if not hasattr(self, "saved_listbox"):
            return
        sel = self.saved_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.saved_timers):
            item = self.saved_timers[idx]
            m, s = divmod(item["seconds"], 60)
            self.min_var.set(str(m))
            self.sec_var.set(f"{s:02d}")
            self._apply_saved_timer(item["name"], item["seconds"])
            self._show_default_feedback(f"✓ Memakai '{item['name']}' ({m:02d}:{s:02d})")

    def _delete_selected_saved_timer(self):
        if not hasattr(self, "saved_listbox"):
            return
        sel = self.saved_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.saved_timers):
            removed = self.saved_timers.pop(idx)
            self._rebuild_preset_menu()
            self._refresh_saved_listbox()
            self._save_config()
            self._show_default_feedback(f"✓ '{removed['name']}' dihapus dari daftar")

    def _apply_preset(self, seconds):
        self.running = False
        self.finished = False
        self.end_time = None
        self.remaining = seconds
        self.session_total = max(1, seconds)
        self._refresh()

    def _quit_app(self):
        self._save_config()
        self.destroy()

    def _check_update(self, silent=False):
        def worker():
            res = timer_updater.check_for_update()
            self.after(0, lambda: self._on_update_checked(res, silent=silent))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_checked(self, res, silent=False):
        if not res.get("ok"):
            if not silent:
                messagebox.showwarning(
                    "Cek Update Timer",
                    res.get("error") or "Gagal memeriksa pembaruan.",
                    parent=self,
                )
            return

        if res.get("has_update"):
            ver = res.get("latest_version", "")
            cur = res.get("current_version", timer_updater.APP_VERSION)
            notes = res.get("release_notes", "")
            msg = f"Versi baru Timer tersedia: v{ver} (terpasang v{cur})."
            if notes:
                msg += f"\n\nCatatan rilis:\n{notes[:300]}"
            msg += "\n\nPerbarui aplikasi sekarang?"
            if messagebox.askyesno("Update Timer Tersedia", msg, parent=self):
                self._apply_update(res.get("download_url", ""))
        elif not silent:
            messagebox.showinfo(
                "Timer Sudah Terbaru",
                f"Anda sudah memakai versi terbaru (v{timer_updater.APP_VERSION}).",
                parent=self,
            )

    def _apply_update(self, download_url):
        def worker():
            res = timer_updater.download_and_apply_update(download_url)
            self.after(0, lambda: self._on_update_applied(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_applied(self, res):
        if res.get("ok"):
            self._save_config()
            self.destroy()
        else:
            messagebox.showerror(
                "Gagal Memperbarui",
                res.get("error") or "Tidak dapat memasang pembaruan.",
                parent=self,
            )

    def _build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        # ========================================================
        # 1. COMPACT MODE CONTAINER (Kartu Mengambang Minimalis Lengkap)
        # ========================================================
        self.compact_card = tk.Frame(self, bg=PANEL_DARK, bd=1, relief="solid",
                                     highlightthickness=1, highlightbackground=BORDER_COLOR)
        self.compact_card.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        self.compact_card.columnconfigure(0, weight=1)
        self.compact_card.rowconfigure(1, weight=1)

        # --------------------------------------------------------
        # Baris 0: Top Bar (Handle Geser + Edit Judul + Edit + View + Menu + Close)
        # --------------------------------------------------------
        self.top_bar = tk.Frame(self.compact_card, bg=PANEL_DARK)
        self.top_bar.grid(row=0, column=0, sticky="ew", padx=3, pady=(3, 1))
        self.top_bar.columnconfigure(1, weight=1)

        self.handle_drag = tk.Label(
            self.top_bar, text=" ⠿ ", bg=PANEL_LIGHT, fg=TEXT_MUTED,
            cursor="fleur", font=("Segoe UI", 8, "bold"), bd=0, padx=3, pady=1
        )
        self.handle_drag.grid(row=0, column=0, sticky="w", padx=(1, 3))
        self._add_hover(self.handle_drag, PANEL_LIGHT, PANEL_HOVER)

        self.compact_title = tk.Entry(
            self.top_bar, textvariable=self.title_var, justify="center",
            bg=PANEL_DARK, fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT,
            relief="flat", highlightthickness=1, highlightcolor=BLUE,
            highlightbackground=PANEL_DARK, font=("Segoe UI", 9, "bold")
        )
        self.compact_title.grid(row=0, column=1, sticky="ew", padx=2)

        self.btn_edit_panel = tk.Button(
            self.top_bar, text="✎", command=lambda: self._open_editor(fullscreen=False),
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8), padx=5, pady=1
        )
        self.btn_edit_panel.grid(row=0, column=2, sticky="e", padx=(2, 1))
        self._add_hover(self.btn_edit_panel, PANEL_LIGHT, PANEL_HOVER)

        self.btn_view_mode = tk.Button(
            self.top_bar, text="👁", command=self._toggle_view_mode,
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8), padx=5, pady=1
        )
        self.btn_view_mode.grid(row=0, column=3, sticky="e", padx=(1, 1))
        self._add_hover(self.btn_view_mode, PANEL_LIGHT, PANEL_HOVER)

        self.btn_menu = tk.Button(
            self.top_bar, text="⚙",
            command=lambda: self.menu.tk_popup(self.winfo_rootx() + self.winfo_width() - 150, self.winfo_rooty() + 26),
            bg=PANEL_LIGHT, fg=TEXT_MUTED, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8), padx=5, pady=1
        )
        self.btn_menu.grid(row=0, column=4, sticky="e", padx=(1, 1))
        self._add_hover(self.btn_menu, PANEL_LIGHT, PANEL_HOVER)

        self.btn_close = tk.Button(
            self.top_bar, text="✕", command=self._quit_app,
            bg=PANEL_LIGHT, fg=TEXT_MUTED, activebackground="#E04848", activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8), padx=5, pady=1
        )
        self.btn_close.grid(row=0, column=5, sticky="e", padx=(1, 1))
        self._add_hover(self.btn_close, PANEL_LIGHT, "#E04848")

        # --------------------------------------------------------
        # Baris 1: Timer Display (Tengah) + Start/Pause + Reset
        # --------------------------------------------------------
        self.middle_frame = tk.Frame(self.compact_card, bg=PANEL_DARK)
        self.middle_frame.grid(row=1, column=0, sticky="nsew", padx=4, pady=1)
        self.middle_frame.columnconfigure(1, weight=1)
        self.middle_frame.rowconfigure(0, weight=1)

        self.compact_start_btn = tk.Button(
            self.middle_frame, text="▶", command=self._toggle,
            bg=BLUE, fg=TEXT_LIGHT, activebackground=BLUE_HOVER, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 11, "bold"), padx=8, pady=2
        )
        self.compact_start_btn.grid(row=0, column=0, sticky="w", padx=(2, 4))

        init_time_str = f"{self.default_duration // 60:02d}:{self.default_duration % 60:02d}"
        self.compact_display = tk.Entry(
            self.middle_frame, justify="center", bg=PANEL_DARK, fg=TEXT_LIGHT,
            insertbackground=TEXT_LIGHT, relief="flat", highlightthickness=1,
            highlightbackground=PANEL_DARK, highlightcolor=BLUE, bd=0,
            font=("Segoe UI Light", 32), cursor="xterm"
        )
        self.compact_display.insert(0, init_time_str)
        self.compact_display.grid(row=0, column=1, sticky="nsew", padx=2)

        self.compact_reset = tk.Button(
            self.middle_frame, text="↺", command=self._reset,
            bg=PANEL_LIGHT, fg=TEXT_MUTED, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 12), padx=6, pady=2
        )
        self.compact_reset.grid(row=0, column=2, sticky="e", padx=(4, 2))
        self._add_hover(self.compact_reset, PANEL_LIGHT, PANEL_HOVER)

        # --------------------------------------------------------
        # Baris 2: Bottom Bar (-1m, +1m, Preset, Info, Resize Grip)
        # --------------------------------------------------------
        self.bottom_bar = tk.Frame(self.compact_card, bg=PANEL_DARK)
        self.bottom_bar.grid(row=2, column=0, sticky="ew", padx=3, pady=(1, 2))
        self.bottom_bar.columnconfigure(3, weight=1)

        self.btn_shrink = tk.Button(
            self.bottom_bar, text=" −1m ", command=lambda: self._add_time(-60),
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 7, "bold"), padx=3, pady=1
        )
        self.btn_shrink.grid(row=0, column=0, sticky="w", padx=(1, 2))
        self._add_hover(self.btn_shrink, PANEL_LIGHT, PANEL_HOVER)

        self.btn_enlarge = tk.Button(
            self.bottom_bar, text=" +1m ", command=lambda: self._add_time(60),
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 7, "bold"), padx=3, pady=1
        )
        self.btn_enlarge.grid(row=0, column=1, sticky="w", padx=(0, 2))
        self._add_hover(self.btn_enlarge, PANEL_LIGHT, PANEL_HOVER)

        self.btn_preset = tk.Button(
            self.bottom_bar, text=" ⏱ ",
            command=lambda: self.preset_menu.tk_popup(self.winfo_rootx() + 65, self.winfo_rooty() + self.winfo_height()),
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 7, "bold"), padx=3, pady=1
        )
        self.btn_preset.grid(row=0, column=2, sticky="w", padx=(0, 4))
        self._add_hover(self.btn_preset, PANEL_LIGHT, PANEL_HOVER)

        self.lbl_info = tk.Label(
            self.bottom_bar, text="Klik angka utk edit  •  Spasi: Mulai", bg=PANEL_DARK, fg=TEXT_MUTED,
            font=("Segoe UI", 7)
        )
        self.lbl_info.grid(row=0, column=3, sticky="ew")

        self.handle_resize = tk.Label(
            self.bottom_bar, text=" ⤡ ", bg=PANEL_LIGHT, fg=TEXT_LIGHT,
            cursor="size_nw_se", font=("Segoe UI", 9, "bold"), bd=0, padx=3, pady=0
        )
        self.handle_resize.grid(row=0, column=4, sticky="e", padx=(2, 1))
        self._add_hover(self.handle_resize, PANEL_LIGHT, PANEL_HOVER)

        # Baris 3: Progress bar tipis 3px di bawah kartu compact
        self.progress_canvas = tk.Canvas(
            self.compact_card, height=3, bg=PANEL_LIGHT, highlightthickness=0, bd=0
        )
        self.progress_canvas.grid(row=3, column=0, sticky="ew")
        self.progress_bar = self.progress_canvas.create_rectangle(0, 0, 290, 3, fill=BLUE, width=0)

        # ========================================================
        # 2. VIEW MODE CONTAINER (HANYA TEKS PENGINGAT & TIMER BERJALAN)
        # ========================================================
        self.view_card = tk.Frame(self, bg=TRANSPARENT_KEY)
        self.view_card.columnconfigure(0, weight=1)
        self.view_card.rowconfigure(1, weight=1)

        self.view_title = tk.Entry(
            self.view_card, textvariable=self.title_var, justify="center",
            bg=TRANSPARENT_KEY, fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT,
            relief="flat", highlightthickness=0, bd=0, font=("Segoe UI", 13, "bold"),
            cursor="xterm"
        )
        self.view_title.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 0))

        self.view_display = tk.Entry(
            self.view_card, justify="center", bg=TRANSPARENT_KEY, fg=TEXT_LIGHT,
            insertbackground=TEXT_LIGHT, relief="flat", highlightthickness=0, bd=0,
            font=("Segoe UI Light", 36), cursor="xterm"
        )
        self.view_display.insert(0, init_time_str)
        self.view_display.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))

        self.view_resize_grip = tk.Label(
            self.view_card, text="⤡", bg=TRANSPARENT_KEY, fg=TEXT_MUTED,
            cursor="size_nw_se", font=("Segoe UI", 8), bd=0
        )
        self.view_resize_grip.place(relx=1.0, rely=1.0, anchor="se", x=-1, y=-1)

        # ========================================================
        # 3. PANEL EDITOR / FULLSCREEN MODE
        # ========================================================
        self.editor = tk.Frame(self, bg=BG_DARK)
        self.editor.columnconfigure(0, weight=1)
        self.editor.rowconfigure(8, weight=1)

        self.editor_title = tk.Entry(
            self.editor, textvariable=self.title_var, bg=BG_DARK,
            fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT, relief="flat",
            highlightthickness=1, highlightbackground=PANEL_DARK, highlightcolor=BLUE,
            font=("Segoe UI", 16, "bold")
        )
        self.editor_title.grid(row=0, column=0, sticky="ew", padx=(20, 8), pady=(16, 4))

        self.editor_tools = tk.Frame(self.editor, bg=BG_DARK)
        self.editor_tools.grid(row=0, column=1, sticky="e", padx=16, pady=(16, 4))
        tk.Checkbutton(
            self.editor_tools, text="Di atas", variable=self.always_var,
            command=self._toggle_topmost, bg=BG_DARK, fg=TEXT_MUTED, selectcolor=PANEL_DARK,
            activebackground=BG_DARK, activeforeground=TEXT_LIGHT, font=("Segoe UI", 9)
        ).pack(side="left")

        btn_fs = tk.Button(
            self.editor_tools, text="⛶ Penuh", command=self._toggle_fullscreen_editor,
            bg=PANEL_DARK, fg=TEXT_LIGHT, relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=8, pady=4
        )
        btn_fs.pack(side="left", padx=(6, 4))
        self._add_hover(btn_fs, PANEL_DARK, PANEL_HOVER)

        btn_view_from_ed = tk.Button(
            self.editor_tools, text="👁 View", command=self._toggle_view_mode,
            bg=BLUE, fg=TEXT_LIGHT, relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=9, pady=4
        )
        btn_view_from_ed.pack(side="left", padx=(0, 4))
        self._add_hover(btn_view_from_ed, BLUE, BLUE_HOVER)

        btn_back_compact = tk.Button(
            self.editor_tools, text="Compact (Esc)", command=lambda: self._set_compact(True),
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=9, pady=4
        )
        btn_back_compact.pack(side="left")
        self._add_hover(btn_back_compact, PANEL_LIGHT, PANEL_HOVER)

        self.editor_display = tk.Label(
            self.editor, text=init_time_str, bg=BG_DARK, fg=TEXT_LIGHT, font=("Segoe UI Light", 64)
        )
        self.editor_display.grid(row=2, column=0, columnspan=2, pady=(6, 2))

        tk.Frame(self.editor, bg=BORDER_COLOR, height=1).grid(
            row=3, column=0, columnspan=2, sticky="ew", padx=32
        )

        # Baris preset cepat di editor
        presets_row = tk.Frame(self.editor, bg=BG_DARK)
        presets_row.grid(row=4, column=0, columnspan=2, pady=(12, 6))
        for label, secs in (("1m", 60), ("5m", 300), ("10m", 600), ("15m", 900), ("25m", 1500), ("45m", 2700)):
            b = tk.Button(
                presets_row, text=label, command=lambda s=secs: self._apply_preset(s),
                bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
                relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=10, pady=4
            )
            b.pack(side="left", padx=3)
            self._add_hover(b, PANEL_LIGHT, PANEL_HOVER)

        quick = tk.Frame(self.editor, bg=BG_DARK)
        quick.grid(row=5, column=0, columnspan=2, pady=(4, 10))
        for label, seconds in (("-1:00", -60), ("+0:30", 30), ("+1:00", 60), ("+5:00", 300), ("+10:00", 600)):
            b = tk.Button(
                quick, text=label, command=lambda s=seconds: self._add_time(s),
                bg=PANEL_DARK, fg=TEXT_MUTED, activebackground=BLUE, activeforeground=TEXT_LIGHT,
                relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=10, pady=5
            )
            b.pack(side="left", padx=3)
            self._add_hover(b, PANEL_DARK, PANEL_HOVER)

        edit = tk.Frame(self.editor, bg=BG_DARK)
        edit.grid(row=6, column=0, columnspan=2, pady=(0, 12))
        tk.Label(edit, text="Durasi:", bg=BG_DARK, fg=TEXT_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=4)
        m_def, s_def = divmod(self.default_duration, 60)
        self.min_var = tk.StringVar(value=str(m_def))
        self.sec_var = tk.StringVar(value=f"{s_def:02d}")
        for var, label in ((self.min_var, "m"), (self.sec_var, "d")):
            sb = tk.Spinbox(edit, from_=0, to=599 if label == "m" else 59,
                            textvariable=var, width=4, justify="center", font=("Segoe UI", 10))
            sb.pack(side="left")
            sb.bind("<Return>", lambda e: self._apply_time())
            tk.Label(edit, text=label, bg=BG_DARK, fg=TEXT_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=(2, 8))

        btn_apply = tk.Button(
            edit, text="Terapkan", command=self._apply_time,
            bg=BLUE, fg=TEXT_LIGHT, relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", 9, "bold"), padx=12, pady=4
        )
        btn_apply.pack(side="left")
        self._add_hover(btn_apply, BLUE, BLUE_HOVER)

        self.btn_set_default = tk.Button(
            edit, text="★ Simpan Default", command=self._set_current_as_default,
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=10, pady=4
        )
        self.btn_set_default.pack(side="left", padx=(8, 0))
        self._add_hover(self.btn_set_default, PANEL_LIGHT, PANEL_HOVER)

        self.lbl_default_status = tk.Label(self.editor, text="", bg=BG_DARK, fg=GREEN_HOVER, font=("Segoe UI", 9, "bold"))
        self.lbl_default_status.grid(row=7, column=0, columnspan=2, pady=(0, 4))

        # Daftar Timer Tersimpan (Profil Favorit: Judul + Durasi)
        saved_box = tk.Frame(self.editor, bg=PANEL_DARK, highlightthickness=1, highlightbackground=BORDER_COLOR)
        saved_box.grid(row=8, column=0, columnspan=2, sticky="nsew", padx=24, pady=(2, 12))
        saved_box.columnconfigure(0, weight=1)
        saved_box.rowconfigure(1, weight=1)

        saved_hdr = tk.Frame(saved_box, bg=PANEL_DARK)
        saved_hdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        saved_hdr.columnconfigure(0, weight=1)
        tk.Label(
            saved_hdr, text="📋 Daftar Timer Tersimpan (klik 2x untuk pakai)",
            bg=PANEL_DARK, fg=TEXT_MUTED, font=("Segoe UI", 9, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w")

        btn_save_item = tk.Button(
            saved_hdr, text="+ Simpan Saat Ini", command=self._save_current_to_list,
            bg=BLUE, fg=TEXT_LIGHT, activebackground=BLUE_HOVER, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8, "bold"), padx=8, pady=2
        )
        btn_save_item.grid(row=0, column=1, padx=(6, 4))
        self._add_hover(btn_save_item, BLUE, BLUE_HOVER)

        btn_use_item = tk.Button(
            saved_hdr, text="▶ Pakai", command=self._use_selected_saved_timer,
            bg=PANEL_LIGHT, fg=TEXT_LIGHT, activebackground=BLUE, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8, "bold"), padx=8, pady=2
        )
        btn_use_item.grid(row=0, column=2, padx=(0, 4))
        self._add_hover(btn_use_item, PANEL_LIGHT, PANEL_HOVER)

        btn_del_item = tk.Button(
            saved_hdr, text="🗑 Hapus", command=self._delete_selected_saved_timer,
            bg=PANEL_LIGHT, fg=RED_SOFT, activebackground=RED, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 8, "bold"), padx=8, pady=2
        )
        btn_del_item.grid(row=0, column=3)
        self._add_hover(btn_del_item, PANEL_LIGHT, RED)

        self.saved_listbox = tk.Listbox(
            saved_box, height=5, bg=BG_DARK, fg=TEXT_LIGHT,
            selectbackground=BLUE, selectforeground=TEXT_LIGHT,
            relief="flat", bd=0, highlightthickness=0, activestyle="none",
            font=("Segoe UI", 10)
        )
        self.saved_listbox.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 8))
        self.saved_listbox.bind("<Double-Button-1>", self._use_selected_saved_timer)
        self.saved_listbox.bind("<Return>", self._use_selected_saved_timer)
        self._refresh_saved_listbox()

        bottom = tk.Frame(self.editor, bg=BG_DARK)
        bottom.grid(row=9, column=0, columnspan=2, sticky="ew", padx=24, pady=(0, 18))
        bottom.columnconfigure(0, weight=1)

        self.editor_start = tk.Button(
            bottom, text="▶  Mulai", command=self._toggle,
            bg=BLUE, fg=TEXT_LIGHT, activebackground=BLUE_HOVER, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 11, "bold"), pady=8
        )
        self.editor_start.grid(row=0, column=0, sticky="ew")

        btn_ed_reset = tk.Button(
            bottom, text="↺  Reset", command=self._reset,
            bg=PANEL_DARK, fg=TEXT_MUTED, activebackground=PANEL_LIGHT, activeforeground=TEXT_LIGHT,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 11, "bold"), padx=18, pady=8
        )
        btn_ed_reset.grid(row=0, column=1, padx=(12, 0))
        self._add_hover(btn_ed_reset, PANEL_DARK, PANEL_HOVER)

    def _is_text_entry_focused(self):
        return isinstance(self.focus_get(), (tk.Entry, tk.Spinbox))

    def _is_title_focused(self):
        return self.focus_get() in (self.compact_title, self.view_title, self.editor_title)

    def _bind_drag_or_edit(self, widget, on_click_action=None):
        """Membedakan antara geser (drag) dan klik (edit):
        - Jika mouse digeser > 4 pixel, jendela berpindah mengikuti mouse
        - Jika mouse hanya diklik tanpa digeser, fungsi edit dipanggil
        """
        def on_press(ev):
            widget._drag_start = (ev.x_root, ev.y_root, self.winfo_x(), self.winfo_y())
            widget._is_dragging = False

        def on_motion(ev):
            if not hasattr(widget, "_drag_start") or widget._drag_start is None:
                return
            sx, sy, wx, wy = widget._drag_start
            dx = ev.x_root - sx
            dy = ev.y_root - sy
            if abs(dx) > 4 or abs(dy) > 4:
                widget._is_dragging = True
                self.geometry(f"+{wx + dx}+{wy + dy}")

        def on_release(ev):
            was_dragging = getattr(widget, "_is_dragging", False)
            widget._is_dragging = False
            widget._drag_start = None
            if was_dragging:
                self._schedule_save_config()
                return "break"
            if on_click_action:
                return on_click_action(ev)

        widget.bind("<ButtonPress-1>", on_press, add="+")
        widget.bind("<B1-Motion>", on_motion, add="+")
        widget.bind("<ButtonRelease-1>", on_release, add="+")

    def _bind_events(self):
        # 1. DRAG MOVE EVENTS DI COMPACT MODE
        drag_targets = (self.handle_drag, self.top_bar, self.compact_card, self.lbl_info)
        for w in drag_targets:
            w.bind("<ButtonPress-1>", self._drag_start_event, add="+")
            w.bind("<B1-Motion>", self._drag_motion_event, add="+")
            w.bind("<ButtonRelease-1>", self._drag_end_event, add="+")

        # 2. DRAG / EDIT EVENTS DI MODE VIEW
        self.view_card.bind("<ButtonPress-1>", self._drag_start_event, add="+")
        self.view_card.bind("<B1-Motion>", self._drag_motion_event, add="+")
        self.view_card.bind("<ButtonRelease-1>", self._drag_end_event, add="+")
        self.view_card.bind("<Button-3>", self._show_menu, add="+")
        self.view_card.bind("<MouseWheel>", self._scale_wheel, add="+")

        self._bind_drag_or_edit(self.view_title, self._on_click_view_title)
        self.view_title.bind("<KeyRelease>", lambda e: self._adjust_view_geometry(), add="+")
        self.view_title.bind("<Return>", lambda e: self._save_title(), add="+")
        self.view_title.bind("<FocusOut>", lambda e: self._save_title(), add="+")
        self.view_title.bind("<Button-3>", self._show_menu, add="+")
        self.view_title.bind("<MouseWheel>", self._scale_wheel, add="+")

        self._bind_drag_or_edit(self.view_display, self._on_click_view_display)
        self.view_display.bind("<FocusOut>", lambda e: self._commit_view_time(), add="+")
        self.view_display.bind("<Return>", lambda e: self._commit_view_time(), add="+")
        self.view_display.bind("<Button-3>", self._show_menu, add="+")
        self.view_display.bind("<MouseWheel>", self._scale_wheel, add="+")

        self.view_resize_grip.bind("<ButtonPress-1>", self._view_resize_grip_start, add="+")
        self.view_resize_grip.bind("<B1-Motion>", self._view_resize_grip_drag, add="+")
        self.view_resize_grip.bind("<ButtonRelease-1>", self._view_resize_grip_end, add="+")

        # Klik tengah mouse (<Button-2>) bisa drag di mana saja
        for w in (self, self.compact_card, self.compact_display, self.middle_frame,
                  self.view_card, self.view_title, self.view_display):
            w.bind("<ButtonPress-2>", self._drag_start_event, add="+")
            w.bind("<B2-Motion>", self._drag_motion_event, add="+")
            w.bind("<ButtonRelease-2>", self._drag_end_event, add="+")

        # 3. RESIZE DRAG EVENTS (Handle sudut compact mode)
        self.handle_resize.bind("<ButtonPress-1>", self._resize_grip_start, add="+")
        self.handle_resize.bind("<B1-Motion>", self._resize_grip_drag, add="+")
        self.handle_resize.bind("<ButtonRelease-1>", self._resize_grip_end, add="+")

        # 4. SCROLL WHEEL RESIZE DI SEMUA CONTAINER
        scroll_targets = (self, self.compact_card, self.middle_frame, self.top_bar, self.bottom_bar,
                          self.view_card, self.view_title, self.view_display)
        for w in scroll_targets:
            w.bind("<MouseWheel>", self._scale_wheel, add="+")

        # 5. EDIT TITLE EVENTS DI COMPACT & EDITOR
        self.compact_title.bind("<Return>", lambda e: self._save_title())
        self.compact_title.bind("<FocusOut>", lambda e: self._save_title())
        self.editor_title.bind("<Return>", lambda e: self._save_title())
        self.editor_title.bind("<FocusOut>", lambda e: self._save_title())

        # 6. EDIT TIMER EVENTS DI COMPACT MODE
        self.compact_display.bind("<Button-1>", self._edit_timer_at_click, add="+")
        self.compact_display.bind("<FocusIn>", lambda event: setattr(self, "_editing_compact_time", True), add="+")
        self.compact_display.bind("<FocusOut>", lambda event: self._commit_compact_time(), add="+")
        self.compact_display.bind("<Return>", lambda event: self._commit_compact_time(), add="+")

        # 7. KEYBOARD SHORTCUTS (aman terhadap fokus Entry/Spinbox)
        self.bind("<space>", self._space_toggle)
        self.bind("<Key-r>", self._on_key_reset)
        self.bind("<Key-R>", self._on_key_reset)
        self.bind("<Key-v>", self._on_key_view)
        self.bind("<Key-V>", self._on_key_view)
        self.bind("<Key-e>", self._on_key_editor)
        self.bind("<Key-E>", self._on_key_editor)
        self.bind("<F11>", lambda e: self._open_editor(fullscreen=True))
        self.bind("<Escape>", lambda e: self._on_escape())

        # Pintasan atur waktu keyboard (- dan + untuk kurangi/tambah waktu 1 menit)
        self.bind("<plus>", self._on_key_plus)
        self.bind("<equal>", self._on_key_plus)
        self.bind("<minus>", self._on_key_minus)
        self.bind("<KP_Add>", self._on_key_plus)
        self.bind("<KP_Subtract>", self._on_key_minus)

        # Pintasan perbesar / perkecil ukuran jendela dengan Control (- dan +)
        self.bind("<Control-plus>", lambda e: self._scale_step(20))
        self.bind("<Control-equal>", lambda e: self._scale_step(20))
        self.bind("<Control-minus>", lambda e: self._scale_step(-20))
        self.bind("<Control-KP_Add>", lambda e: self._scale_step(20))
        self.bind("<Control-KP_Subtract>", lambda e: self._scale_step(-20))

        # Pintasan tombol panah untuk nudge & resize
        self.bind("<Control-Alt-Left>", lambda e: self._nudge(-12, 0))
        self.bind("<Control-Alt-Right>", lambda e: self._nudge(12, 0))
        self.bind("<Control-Alt-Up>", lambda e: self._nudge(0, -12))
        self.bind("<Control-Alt-Down>", lambda e: self._nudge(0, 12))
        self.bind("<Control-Shift-Up>", lambda e: self._scale_step(20))
        self.bind("<Control-Shift-Down>", lambda e: self._scale_step(-20))

        # Menu konteks klik kanan & double-click buka editor HANYA di area non-input
        for w in (self, self.compact_card, self.middle_frame, self.top_bar, self.bottom_bar, self.compact_display):
            w.bind("<Button-3>", self._show_menu, add="+")
        for w in (self.compact_card, self.top_bar, self.bottom_bar, self.lbl_info):
            w.bind("<Double-Button-1>", lambda e: self._open_editor(fullscreen=False), add="+")

    def _on_key_reset(self, event=None):
        if self._is_text_entry_focused():
            return
        self._reset()
        return "break"

    def _on_key_view(self, event=None):
        if self._is_text_entry_focused():
            return
        self._toggle_view_mode()
        return "break"

    def _on_key_editor(self, event=None):
        if self._is_text_entry_focused():
            return
        self._open_editor(fullscreen=False)
        return "break"

    def _on_escape(self):
        # Jika sedang mengedit angka atau judul, batalkan editan tanpa keluar mode
        if self._editing_compact_time:
            self._editing_compact_time = False
            self.focus_set()
            self._refresh()
            return "break"
        if self._editing_view_time:
            self._editing_view_time = False
            self.focus_set()
            self._refresh()
            return "break"
        if self._is_title_focused():
            self.title_var.set(self.saved_title)
            self.focus_set()
            if self.view_mode:
                self._adjust_view_geometry()
            return "break"
        if not self.compact or self.view_mode:
            self._set_compact(True)
            return "break"

    # ========================================================
    # CLICK / EDIT HANDLERS DI MODE VIEW
    # ========================================================
    def _on_click_view_title(self, event):
        self.view_title.focus_set()
        self.after_idle(lambda: self.view_title.selection_range(0, tk.END))

    def _on_click_view_display(self, event):
        if not self.running:
            self._editing_view_time = True
            self.view_display.focus_set()
            self.after_idle(lambda: self.view_display.selection_range(0, tk.END))
        else:
            self._toggle()

    def _commit_view_time(self):
        if self.running:
            self._editing_view_time = False
            return
        parsed = parse_time_input(self.view_display.get())
        if parsed is not None:
            self.remaining = parsed
            self.session_total = max(1, parsed)
            self.finished = False
        self._editing_view_time = False
        self.focus_set()
        self._refresh()
        if self.view_mode:
            self._adjust_view_geometry()

    # ========================================================
    # MOVE / DRAG LOGIC
    # ========================================================
    def _drag_start_event(self, event):
        if not self._scaling:
            self._drag_start = (event.x_root, event.y_root, self.winfo_x(), self.winfo_y())

    def _drag_motion_event(self, event):
        if self._drag_start and not self._scaling:
            sx, sy, wx, wy = self._drag_start
            dx = event.x_root - sx
            dy = event.y_root - sy
            self.geometry(f"+{wx + dx}+{wy + dy}")

    def _drag_end_event(self, event):
        if self._drag_start:
            self._drag_start = None
            self._schedule_save_config()

    def _nudge(self, dx, dy):
        self.geometry(f"+{self.winfo_x() + dx}+{self.winfo_y() + dy}")
        self._schedule_save_config()
        return "break"

    # ========================================================
    # RESIZE / SCALING LOGIC
    # ========================================================
    def _scale_step(self, delta):
        if self.view_mode:
            font_delta = 2 if delta > 0 else -2
            self.view_font_size = max(9, min(48, self.view_font_size + font_delta))
            self._adjust_view_geometry()
            self._schedule_save_config()
        elif self.compact:
            self._resize_compact(delta)
            self._schedule_save_config()

    def _resize_grip_start(self, event):
        if self.compact and not self.view_mode:
            self._resize_start_data = {
                "x_root": event.x_root,
                "y_root": event.y_root,
                "width": self.winfo_width(),
                "height": self.winfo_height(),
            }

    def _resize_grip_drag(self, event):
        if self.compact and not self.view_mode and hasattr(self, "_resize_start_data"):
            d = self._resize_start_data
            dx = event.x_root - d["x_root"]
            dy = event.y_root - d["y_root"]
            delta = max(dx, dy)
            new_w = max(200, min(800, d["width"] + delta))
            new_h = max(96, min(400, int(new_w * 0.45)))
            self._apply_compact_size(new_w, new_h)

    def _resize_grip_end(self, event):
        if hasattr(self, "_resize_start_data"):
            del self._resize_start_data
            self._schedule_save_config()

    def _view_resize_grip_start(self, event):
        if self.view_mode:
            self._view_resize_start = {
                "x": event.x_root,
                "y": event.y_root,
                "size": self.view_font_size,
            }

    def _view_resize_grip_drag(self, event):
        if self.view_mode and hasattr(self, "_view_resize_start"):
            dx = event.x_root - self._view_resize_start["x"]
            step = dx // 12
            new_size = max(9, min(48, self._view_resize_start["size"] + step))
            if new_size != self.view_font_size:
                self.view_font_size = new_size
                self._adjust_view_geometry()

    def _view_resize_grip_end(self, event):
        if hasattr(self, "_view_resize_start"):
            del self._view_resize_start
            self._schedule_save_config()

    def _scale_wheel(self, event):
        delta = 20 if event.delta > 0 else -20
        self._scale_step(delta)

    def _resize_compact(self, delta):
        new_w = max(200, min(800, self.winfo_width() + delta))
        new_h = max(96, min(400, int(new_w * 0.45)))
        self._apply_compact_size(new_w, new_h)

    def _apply_compact_size(self, width, height):
        self._scaling = True
        self.compact_width = width
        self.compact_height = height
        self.geometry(f"{width}x{height}+{self.winfo_x()}+{self.winfo_y()}")

        title_size = max(8, min(16, round(width / 26)))
        timer_size = max(18, min(60, round(width / 7.5)))
        btn_size = max(8, min(14, round(width / 22)))

        self.compact_title.config(font=("Segoe UI", title_size, "bold"))
        self.compact_display.config(font=("Segoe UI Light", timer_size))
        self.compact_start_btn.config(font=("Segoe UI", btn_size, "bold"))
        self.compact_reset.config(font=("Segoe UI", btn_size))
        self._update_progress_bar()

        self.after(60, lambda: setattr(self, "_scaling", False))

    # ========================================================
    # VIEW MODE GEOMETRY ADJUSTMENT (Menyesuaikan Panjang Teks)
    # ========================================================
    def _adjust_view_geometry(self):
        if not self.view_mode:
            return

        title_text = self.title_var.get() or "Timer saya"
        t_font = tkFont.Font(family="Segoe UI", size=self.view_font_size, weight="bold")
        d_font = tkFont.Font(family="Segoe UI Light", size=int(self.view_font_size * 2.7))

        w_title = t_font.measure(title_text)
        timer_text = self.view_display.get() or "10:00"
        w_timer = d_font.measure(timer_text)

        needed_w = max(w_title, w_timer) + 36
        needed_w = max(120, min(1400, needed_w))

        needed_h = int(self.view_font_size * 4.4) + 12
        needed_h = max(48, min(600, needed_h))

        self.geometry(f"{needed_w}x{needed_h}+{self.winfo_x()}+{self.winfo_y()}")
        self.view_title.config(font=("Segoe UI", self.view_font_size, "bold"))
        self.view_display.config(font=("Segoe UI Light", int(self.view_font_size * 2.7)))

    def _toggle_view_mode(self):
        """Beralih antara Mode Kontrol Compact dan Mode View."""
        if self.fullscreen_editor:
            self.attributes("-fullscreen", False)
            self.fullscreen_editor = False

        if not self.view_mode:
            self.view_mode = True
            self.compact = False
            self.overrideredirect(True)
            self.editor.grid_remove()
            self.compact_card.grid_remove()
            self.view_card.grid(row=0, column=0, sticky="nsew")
            self._apply_transparency(self.transparent_var.get())
            self._adjust_view_geometry()
        else:
            self.view_mode = False
            self.view_card.grid_remove()
            self._set_compact(True)

    # ========================================================
    # DIRECT TIME & TITLE EDITING DI COMPACT MODE
    # ========================================================
    def _edit_timer_at_click(self, event):
        if not self.running:
            self._editing_compact_time = True
            self.compact_display.focus_set()
            self.after_idle(lambda: self.compact_display.selection_range(0, tk.END))
        else:
            self._toggle()

    def _commit_compact_time(self):
        if self.running:
            self._editing_compact_time = False
            return
        parsed = parse_time_input(self.compact_display.get())
        if parsed is not None:
            self.remaining = parsed
            self.session_total = max(1, parsed)
            self.finished = False
        self._editing_compact_time = False
        self.focus_set()
        self._refresh()

    def _space_toggle(self, event=None):
        # Biarkan Spasi mengetik spasi normal saat fokus ada di kolom judul
        if self._is_title_focused():
            return
        if self._editing_compact_time:
            self._commit_compact_time()
        if getattr(self, "_editing_view_time", False):
            self._commit_view_time()
        self._toggle()
        return "break"

    def _save_title(self):
        val = self.title_var.get().strip() or "Timer saya"
        self.saved_title = val
        self.title_var.set(val)
        self.title(val)
        self.focus_set()
        self._schedule_save_config()
        if self.view_mode:
            self._adjust_view_geometry()

    # ========================================================
    # TIMER ENGINE
    # ========================================================
    def _current_remaining(self):
        if self.running and self.end_time is not None:
            return max(0, int(self.end_time - time.monotonic()))
        return max(0, self.remaining)

    def _toggle(self):
        if self.running:
            self.remaining = self._current_remaining()
            self.running = False
            self.end_time = None
        elif self.remaining > 0:
            self.finished = False
            if self.session_total < self.remaining:
                self.session_total = self.remaining
            self.end_time = time.monotonic() + self.remaining
            self.running = True
        elif self.finished:
            # Jika sudah habis (00:00), tekan Spasi/Mulai langsung reset ke default
            self._reset()
            return
        self._refresh()

    def _reset(self):
        self.running = False
        self.finished = False
        self.end_time = None
        self.remaining = self.default_duration
        self.session_total = max(1, self.default_duration)
        self._refresh()

    def _add_time(self, seconds):
        if getattr(self, "_editing_compact_time", False):
            self._commit_compact_time()
        if getattr(self, "_editing_view_time", False):
            self._commit_view_time()
        new_rem = max(0, self._current_remaining() + seconds)
        self.remaining = new_rem
        if new_rem > 0:
            self.finished = False
        if new_rem > self.session_total:
            self.session_total = new_rem
        if self.running:
            self.end_time = time.monotonic() + self.remaining
        self._refresh()

    def _on_key_plus(self, event=None):
        if self._is_text_entry_focused():
            return
        self._add_time(60)
        return "break"

    def _on_key_minus(self, event=None):
        if self._is_text_entry_focused():
            return
        self._add_time(-60)
        return "break"

    def _apply_time(self):
        try:
            m = max(0, int(self.min_var.get()))
            s = min(59, max(0, int(self.sec_var.get())))
            total = m * 60 + s
            self.remaining = total
            self.session_total = max(1, total)
        except ValueError:
            return
        self.running = False
        self.finished = False
        self.end_time = None
        self._refresh()

    def _show_set_time(self):
        if self.compact or self.view_mode:
            self._open_editor(fullscreen=False)
        else:
            self.editor_title.focus_set()

    def _update_progress_bar(self):
        if not hasattr(self, "progress_canvas"):
            return
        w = max(1, self.progress_canvas.winfo_width())
        if w <= 1:
            w = self.compact_width
        total = max(1, self.session_total)
        ratio = max(0.0, min(1.0, self.remaining / total))
        fill_w = int(w * ratio)
        if self.finished or self.remaining == 0:
            color = RED
            fill_w = w
        elif self.remaining <= 10 and self.running:
            color = AMBER
        elif self.running:
            color = GREEN
        else:
            color = BLUE
        self.progress_canvas.coords(self.progress_bar, 0, 0, fill_w, 3)
        self.progress_canvas.itemconfig(self.progress_bar, fill=color)

    def _refresh(self):
        self.remaining = self._current_remaining()
        if self.running and self.remaining <= 0:
            self.running = False
            self.finished = True
            self.end_time = None
            self.remaining = 0
            self.bell()

        minutes, seconds = divmod(self.remaining, 60)
        text = f"{minutes:02d}:{seconds:02d}"

        if not self._editing_compact_time:
            self.compact_display.delete(0, tk.END)
            self.compact_display.insert(0, text)

        if not getattr(self, "_editing_view_time", False):
            self.view_display.delete(0, tk.END)
            self.view_display.insert(0, text)

        self.editor_display.config(text=text)

        if self.running:
            self.compact_start_btn.config(text="Ⅱ", bg=AMBER, activebackground="#FBBF24")
            self.editor_start.config(text="Ⅱ  Jeda", bg=AMBER, activebackground="#FBBF24")
        elif self.finished:
            self.compact_start_btn.config(text="↺", bg=RED, activebackground=RED_SOFT)
            self.editor_start.config(text="↺  Reset", bg=RED, activebackground=RED_SOFT)
        else:
            self.compact_start_btn.config(text="▶", bg=BLUE, activebackground=BLUE_HOVER)
            self.editor_start.config(text="▶  Mulai", bg=BLUE, activebackground=BLUE_HOVER)

        self._update_progress_bar()
        self._restore_info_label()

        if self.finished:
            self._flash_state = not self._flash_state

        self._update_text_color()

        if self._editing_compact_time or getattr(self, "_editing_view_time", False):
            if self.running:
                self._editing_compact_time = False
                self._editing_view_time = False
            else:
                if self.compact or self.view_mode:
                    self.after(250, self._refresh)
                return

        if self.running or self.finished:
            self.after(250 if self.running else 600, self._refresh)
        elif self.compact or self.view_mode:
            self.after(1000, self._refresh)

    # ========================================================
    # TRANSPARENCY & THEMES
    # ========================================================
    def _apply_transparency(self, enabled):
        self.transparent = enabled
        if sys.platform == "win32" and enabled:
            self.configure(bg=TRANSPARENT_KEY)
            self.attributes("-transparentcolor", TRANSPARENT_KEY)
            self.compact_card.configure(bg=PANEL_DARK, highlightbackground=BORDER_COLOR)
            self.top_bar.configure(bg=PANEL_DARK)
            self.middle_frame.configure(bg=PANEL_DARK)
            self.bottom_bar.configure(bg=PANEL_DARK)
            self.compact_display.configure(bg=PANEL_DARK)
            self.compact_title.configure(bg=PANEL_DARK)
            self.lbl_info.configure(bg=PANEL_DARK)
            # Di Mode View dibuat transparan murni
            self.view_card.configure(bg=TRANSPARENT_KEY)
            self.view_title.configure(bg=TRANSPARENT_KEY)
            self.view_display.configure(bg=TRANSPARENT_KEY)
            self.view_resize_grip.configure(bg=TRANSPARENT_KEY)
        else:
            self.attributes("-transparentcolor", "")
            self.configure(bg=BG_DARK)
            self.compact_card.configure(bg=PANEL_DARK, highlightbackground=BORDER_COLOR)
            self.top_bar.configure(bg=PANEL_DARK)
            self.middle_frame.configure(bg=PANEL_DARK)
            self.bottom_bar.configure(bg=PANEL_DARK)
            self.compact_display.configure(bg=PANEL_DARK)
            self.compact_title.configure(bg=PANEL_DARK)
            self.lbl_info.configure(bg=PANEL_DARK)
            self.view_card.configure(bg=PANEL_DARK)
            self.view_title.configure(bg=PANEL_DARK)
            self.view_display.configure(bg=PANEL_DARK)
            self.view_resize_grip.configure(bg=PANEL_DARK)

        self._update_text_color()

    def _toggle_transparent(self):
        self._apply_transparency(self.transparent_var.get())

    def _set_text_mode(self, mode):
        self.text_mode = mode
        self._update_text_color()

    def _update_text_color(self):
        # Warna untuk Compact & Editor selalu di atas background gelap (PANEL_DARK / BG_DARK)
        if self.finished:
            timer_fg = RED_SOFT if self._flash_state else TEXT_LIGHT
        elif self.running and self.remaining <= 10:
            timer_fg = AMBER
        else:
            timer_fg = TEXT_LIGHT

        if hasattr(self, "compact_display"):
            self.compact_display.config(fg=timer_fg, insertbackground=TEXT_LIGHT)
        if hasattr(self, "compact_title"):
            self.compact_title.config(fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT)
        if hasattr(self, "editor_display"):
            self.editor_display.config(fg=timer_fg)
        if hasattr(self, "editor_title"):
            self.editor_title.config(fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT)

        # Kontras otomatis hanya berlaku untuk Mode View saat background transparan aktif
        if self.view_mode and self.transparent_var.get():
            if self.text_mode == "light":
                view_color = TEXT_LIGHT
            elif self.text_mode == "dark":
                view_color = TEXT_DARK
            else:
                try:
                    rx = self.winfo_rootx() + self.winfo_width() // 2
                    ry = self.winfo_rooty() + self.winfo_height() // 2
                    r, g, b = screen_color(rx, ry)
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    view_color = TEXT_DARK if lum > 170 else TEXT_LIGHT
                except Exception:
                    view_color = TEXT_LIGHT
        else:
            view_color = TEXT_LIGHT

        view_timer_fg = RED_SOFT if (self.finished and self._flash_state) else view_color
        if hasattr(self, "view_display"):
            self.view_display.config(fg=view_timer_fg, insertbackground=view_color)
        if hasattr(self, "view_title"):
            self.view_title.config(fg=view_color, insertbackground=view_color)

    # ========================================================
    # WINDOW MODES (COMPACT vs PANEL EDITOR / FULLSCREEN)
    # ========================================================
    def _set_compact(self, compact):
        self.compact = compact
        self.view_mode = False
        if compact:
            if self.fullscreen_editor:
                self.attributes("-fullscreen", False)
                self.fullscreen_editor = False
            self.overrideredirect(True)
            self._apply_transparency(self.transparent_var.get())
            self._apply_compact_size(self.compact_width, self.compact_height)
            self.editor.grid_remove()
            self.view_card.grid_remove()
            self.compact_card.grid()
        else:
            self.overrideredirect(False)
            self.attributes("-transparentcolor", "")
            self.configure(bg=BG_DARK)
            self.compact_card.grid_remove()
            self.view_card.grid_remove()
            self.editor.grid(row=0, column=0, sticky="nsew")
            self.geometry(self.normal_geometry)
            self.editor_title.focus_set()
            self.editor_title.selection_range(0, tk.END)

    def _toggle_fullscreen_editor(self):
        if self.compact or self.view_mode:
            self._open_editor(fullscreen=True)
            return
        self.fullscreen_editor = not self.fullscreen_editor
        self.attributes("-fullscreen", self.fullscreen_editor)

    def _open_editor(self, fullscreen=False):
        if self.compact or self.view_mode:
            self.view_mode = False
            self.view_card.grid_remove()
            self._set_compact(False)
            if fullscreen:
                self.attributes("-fullscreen", True)
                self.fullscreen_editor = True
            rem = self._current_remaining()
            m, s = divmod(rem if rem > 0 else self.default_duration, 60)
            self.min_var.set(str(m))
            self.sec_var.set(f"{s:02d}")
        else:
            if fullscreen and not self.fullscreen_editor:
                self.attributes("-fullscreen", True)
                self.fullscreen_editor = True
            else:
                self._set_compact(True)

    def _toggle_topmost(self):
        self.attributes("-topmost", self.always_var.get())

    def _show_menu(self, event):
        self.menu.tk_popup(event.x_root, event.y_root)


if __name__ == "__main__":
    app = TimerApp()
    app.mainloop()
