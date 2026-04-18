# -*- coding: utf-8 -*-
import asyncio
import logging
import os
import sys
import threading
import json
import urllib.request
import urllib.error
import subprocess
import tempfile
import shutil
from datetime import datetime

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# ==============================================================
# ВЕРСИЯ — меняй при каждом обновлении
# ==============================================================
VERSION = "1.0.0"

# ==============================================================
# GITHUB — вставь свои данные
# GITHUB_USER = твой username на GitHub
# GITHUB_REPO = название репозитория
# ==============================================================
GITHUB_USER = "ВАШ_GITHUB_USERNAME"
GITHUB_REPO = "luckyfilms-bot"
GITHUB_API  = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/latest"

# ==============================================================
# КОНФИГ
# ==============================================================
def get_base_path():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def load_token() -> str:
    path = os.path.join(get_base_path(), "config.txt")
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("BOT_TOKEN="):
                token = line.split("=", 1)[1].strip()
                if token and token != "ВСТАВЬ_ТОКЕН_СЮДА":
                    return token
    return ""

# ==============================================================
# ДАННЫЕ
# ==============================================================
def get_data_path():
    return os.path.join(get_base_path(), "data.json")

DEFAULT_DATA = {
    "sponsors": [
        {"id": "sponsor_1", "text": "CinemaHub",  "url": "https://t.me/durov"},
        {"id": "sponsor_2", "text": "MovieWorld", "url": "https://t.me/telegram"},
        {"id": "sponsor_3", "text": "FilmZone",   "url": "https://t.me/durov"},
    ],
    "movies": {
        "407": "Младенец на прогулке (1994)",
        "001": "Побег из Шоушенка (1994)",
        "002": "Крёстный отец (1972)",
        "003": "Тёмный рыцарь (2008)",
    }
}

def load_data() -> dict:
    path = get_data_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_DATA))

def save_data(data: dict):
    path = get_data_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

app_data = load_data()

def get_sponsors():
    return app_data.get("sponsors", [])

def get_movies():
    return app_data.get("movies", {})

# ==============================================================
# СТИКЕРЫ
# ==============================================================
STICKER_WELCOME     = "CAACAgIAAxkBAAIFAWfxAAGBSfpBh_aVBpFTAAGG0LwbbQACZBQAAqMOIEs3Pj_3OIZSEQQ"
STICKER_SUBSCRIBED  = "CAACAgIAAxkBAAIFA2fxAAGDpE1bGFNLAAFqRbWL04G4ekAAAmkUAAJqjCBLfX8VXPm0CJEEQ"
STICKER_MOVIE_FOUND = "CAACAgIAAxkBAAIFBWfxAAGFhFJvZ_4C7wABZ1yCfQWXTloAAuMDAAJIehlLeCb_-9J_5p0E"
STICKER_ERROR       = "CAACAgIAAxkBAAIFB2fxAAGHZf2bRwU_bxAHlOaOyfW4tQACEQADwDZMK4iBhOTe1-AYBA"

# ==============================================================
# СТАТИСТИКА
# ==============================================================
stats = {
    "total_users":   set(),
    "active_today":  set(),
    "codes_found":   0,
    "codes_wrong":   0,
    "subscriptions": 0,
    "start_time":    datetime.now(),
}

# ==============================================================
# ЦВЕТА
# ==============================================================
BG     = "#0d0d0d"
BG2    = "#161616"
BG3    = "#1f1f1f"
ACCENT = "#c8a96e"
ACCENT2= "#e8c98e"
FG     = "#f0f0f0"
FG2    = "#999999"
GREEN  = "#4caf7d"
RED    = "#e05c5c"
YELLOW = "#e0b84a"
BLUE   = "#5b9bd5"
BORDER = "#2a2a2a"

# ==============================================================
# СИСТЕМА ОБНОВЛЕНИЙ
# ==============================================================
def check_for_updates():
    """
    Проверяет последний релиз на GitHub.
    Возвращает (latest_version, download_url) или (None, None).
    """
    try:
        req = urllib.request.Request(
            GITHUB_API,
            headers={"User-Agent": "LuckyFilms-Bot"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())

        latest_tag = data.get("tag_name", "").lstrip("v")
        assets     = data.get("assets", [])

        # Ищем .exe в релизе
        download_url = None
        for asset in assets:
            if asset["name"].endswith(".exe"):
                download_url = asset["browser_download_url"]
                break

        if not latest_tag or not download_url:
            return None, None

        return latest_tag, download_url

    except Exception:
        return None, None


def version_tuple(v: str):
    """Конвертирует "1.2.3" в (1, 2, 3) для сравнения."""
    try:
        return tuple(int(x) for x in v.strip().split("."))
    except Exception:
        return (0,)


def do_update(download_url: str, progress_cb=None):
    """
    Скачивает новый exe во временный файл,
    создаёт .bat который заменяет старый exe и перезапускает.
    """
    current_exe = sys.executable if getattr(sys, "frozen", False) else None
    if not current_exe:
        return False

    try:
        # Скачиваем новый exe
        tmp_path = os.path.join(tempfile.gettempdir(), "LuckyFilms_new.exe")

        req = urllib.request.Request(
            download_url,
            headers={"User-Agent": "LuckyFilms-Bot"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 8192

            with open(tmp_path, "wb") as f:
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb and total:
                        progress_cb(downloaded / total * 100)

        # Создаём bat-файл который:
        # 1. Ждёт пока закроется текущий процесс
        # 2. Заменяет exe
        # 3. Запускает новый
        bat_path = os.path.join(tempfile.gettempdir(), "lucky_update.bat")
        bat_content = f"""@echo off
timeout /t 2 /nobreak >nul
move /y "{tmp_path}" "{current_exe}"
start "" "{current_exe}"
del "%~f0"
"""
        with open(bat_path, "w", encoding="ascii") as f:
            f.write(bat_content)

        # Запускаем bat скрыто и выходим
        subprocess.Popen(
            ["cmd.exe", "/c", bat_path],
            creationflags=subprocess.CREATE_NO_WINDOW
            if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        )
        return True

    except Exception as e:
        print(f"Ошибка обновления: {e}")
        return False


# ==============================================================
# ОКНО ОБНОВЛЕНИЯ
# ==============================================================
class UpdateWindow(tk.Toplevel):
    def __init__(self, parent, latest_version: str, download_url: str):
        super().__init__(parent)
        self.title("Обновление")
        self.geometry("420x220")
        self.configure(bg=BG2)
        self.resizable(False, False)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", lambda: None)  # нельзя закрыть крестиком

        self.download_url = download_url
        self.latest       = latest_version

        self._build()

    def _build(self):
        tk.Label(self, text="🎬  Доступно обновление!",
                 font=("Segoe UI", 14, "bold"), bg=BG2, fg=FG).pack(pady=(24, 4))

        tk.Label(self,
                 text=f"Текущая версия:  {VERSION}\nНовая версия:      {self.latest}",
                 font=("Segoe UI", 11), bg=BG2, fg=FG2,
                 justify="center").pack(pady=8)

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", padx=20, pady=10)

        # Прогресс-бар (скрыт до начала загрузки)
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(
            self, variable=self.progress_var,
            maximum=100, length=360, mode="determinate"
        )

        self.status_label = tk.Label(self, text="",
                                     font=("Segoe UI", 9), bg=BG2, fg=FG2)

        btn_frame = tk.Frame(self, bg=BG2)
        btn_frame.pack(pady=8)

        self.update_btn = tk.Button(
            btn_frame, text="Обновить сейчас",
            font=("Segoe UI", 10), bg=GREEN, fg="#000000",
            activebackground="#3d9e6d", relief="flat",
            cursor="hand2", padx=20, pady=8,
            command=self._start_update
        )
        self.update_btn.pack(side="left", padx=8)

        tk.Button(
            btn_frame, text="Пропустить",
            font=("Segoe UI", 10), bg=BG3, fg=FG2,
            activebackground=BG, relief="flat",
            cursor="hand2", padx=20, pady=8,
            command=self.destroy
        ).pack(side="left", padx=8)

    def _start_update(self):
        self.update_btn.config(state="disabled", text="Загрузка...")
        self.progress_bar.pack(padx=30, pady=(0, 4))
        self.status_label.pack()

        def run():
            def on_progress(pct):
                self.progress_var.set(pct)
                self.status_label.config(
                    text=f"Загрузка... {int(pct)}%"
                )

            ok = do_update(self.download_url, progress_cb=on_progress)

            if ok:
                self.status_label.config(text="Установка... Перезапуск.")
                self.after(1000, self._quit_for_update)
            else:
                self.status_label.config(
                    text="Ошибка загрузки. Попробуй позже.", fg=RED
                )
                self.update_btn.config(state="normal", text="Обновить сейчас")

        threading.Thread(target=run, daemon=True).start()

    def _quit_for_update(self):
        self.master.destroy()
        sys.exit(0)


# ==============================================================
# DASHBOARD GUI
# ==============================================================
class Dashboard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Lucky Films  •  Dashboard  •  v{VERSION}")
        self.geometry("1100x700")
        self.minsize(900, 600)
        self.configure(bg=BG)
        self.card_vars = {}
        self._style()
        self._build()
        self._update_uptime()

    def _style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview",
            background=BG3, foreground=FG, fieldbackground=BG3,
            rowheight=32, font=("Segoe UI", 10), borderwidth=0)
        style.configure("Treeview.Heading",
            background=BG2, foreground=ACCENT,
            font=("Segoe UI", 10, "bold"), relief="flat", borderwidth=0)
        style.map("Treeview",
            background=[("selected", "#2a2a2a")],
            foreground=[("selected", ACCENT2)])

    def _build(self):
        sidebar = tk.Frame(self, bg=BG2, width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        logo = tk.Frame(sidebar, bg=BG2)
        logo.pack(fill="x", pady=(24, 8), padx=20)
        tk.Label(logo, text="🎬", font=("Segoe UI", 28), bg=BG2, fg=ACCENT).pack(anchor="w")
        tk.Label(logo, text="Lucky Films", font=("Segoe UI", 16, "bold"), bg=BG2, fg=FG).pack(anchor="w")
        tk.Label(logo, text=f"v{VERSION}", font=("Segoe UI", 9), bg=BG2, fg=FG2).pack(anchor="w")

        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=16, pady=16)

        self.nav_buttons = {}
        for key, label in [
            ("overview", "  📊  Обзор"),
            ("movies",   "  🎬  Фильмы"),
            ("sponsors", "  📢  Спонсоры"),
            ("logs",     "  📋  Логи"),
        ]:
            btn = tk.Button(
                sidebar, text=label, anchor="w",
                font=("Segoe UI", 11), bg=BG2, fg=FG2,
                activebackground=BG3, activeforeground=ACCENT,
                relief="flat", bd=0, cursor="hand2",
                padx=16, pady=10,
                command=lambda k=key: self._nav(k)
            )
            btn.pack(fill="x", padx=8, pady=1)
            self.nav_buttons[key] = btn

        # Кнопка проверки обновлений
        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=16, pady=8)
        tk.Button(
            sidebar, text="  🔄  Проверить обновления",
            anchor="w", font=("Segoe UI", 10), bg=BG2, fg=FG2,
            activebackground=BG3, activeforeground=ACCENT,
            relief="flat", bd=0, cursor="hand2", padx=16, pady=8,
            command=self._manual_check_update
        ).pack(fill="x", padx=8)

        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=16, pady=8, side="bottom")
        sf = tk.Frame(sidebar, bg=BG2)
        sf.pack(side="bottom", fill="x", padx=20, pady=16)
        self.status_dot   = tk.Label(sf, text="⬤", font=("Segoe UI", 10), bg=BG2, fg=RED)
        self.status_dot.pack(side="left")
        self.status_label = tk.Label(sf, text="  Остановлен", font=("Segoe UI", 10), bg=BG2, fg=FG2)
        self.status_label.pack(side="left")

        self.main = tk.Frame(self, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        self.pages = {
            "overview":  self._build_overview(self.main),
            "movies":    self._build_movies(self.main),
            "sponsors":  self._build_sponsors(self.main),
            "logs":      self._build_logs(self.main),
        }
        self._nav("overview")

    def _nav(self, key):
        for page in self.pages.values():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        for k, btn in self.nav_buttons.items():
            btn.config(bg=BG3 if k == key else BG2,
                       fg=ACCENT if k == key else FG2)

    # ── ОБЗОР ─────────────────────────────────────────────────
    def _build_overview(self, parent):
        page = tk.Frame(parent, bg=BG)

        hdr = tk.Frame(page, bg=BG)
        hdr.pack(fill="x", padx=30, pady=(28, 20))
        tk.Label(hdr, text="Обзор", font=("Segoe UI", 20, "bold"),
                 bg=BG, fg=FG).pack(side="left")
        self.uptime_label = tk.Label(hdr, text="Uptime: 00:00:00",
                                     font=("Segoe UI", 10), bg=BG, fg=FG2)
        self.uptime_label.pack(side="right", pady=6)

        grid = tk.Frame(page, bg=BG)
        grid.pack(fill="x", padx=30)

        for i, (key, label, icon, color) in enumerate([
            ("total_users",   "Пользователей",     "👤", BLUE),
            ("active_today",  "Активны сегодня",   "📅", GREEN),
            ("codes_found",   "Кодов найдено",     "✅", GREEN),
            ("codes_wrong",   "Неверных кодов",    "❌", RED),
            ("subscriptions", "Проверок пройдено", "🔓", ACCENT),
            ("movies_count",  "Фильмов в базе",    "🎬", BLUE),
        ]):
            card = tk.Frame(grid, bg=BG3)
            card.grid(row=i // 3, column=i % 3, padx=8, pady=8, sticky="nsew")
            grid.columnconfigure(i % 3, weight=1)

            top = tk.Frame(card, bg=BG3)
            top.pack(fill="x", padx=18, pady=(16, 4))
            tk.Label(top, text=icon, font=("Segoe UI", 14), bg=BG3, fg=color).pack(side="left")
            tk.Label(top, text=label, font=("Segoe UI", 9), bg=BG3, fg=FG2).pack(side="left", padx=6)

            var = tk.StringVar(value="0")
            self.card_vars[key] = var
            tk.Label(card, textvariable=var, font=("Segoe UI", 28, "bold"),
                     bg=BG3, fg=FG).pack(anchor="w", padx=18, pady=(0, 16))
            tk.Frame(card, bg=color, height=3).pack(fill="x", side="bottom")

        return page

    # ── ФИЛЬМЫ ────────────────────────────────────────────────
    def _build_movies(self, parent):
        page = tk.Frame(parent, bg=BG)

        hdr = tk.Frame(page, bg=BG)
        hdr.pack(fill="x", padx=30, pady=(28, 16))
        tk.Label(hdr, text="Фильмы", font=("Segoe UI", 20, "bold"),
                 bg=BG, fg=FG).pack(side="left")
        bf = tk.Frame(hdr, bg=BG)
        bf.pack(side="right")
        self._btn(bf, "+ Добавить", GREEN, self._add_movie).pack(side="left", padx=4)
        self._btn(bf, "✕ Удалить",  RED,   self._del_movie).pack(side="left", padx=4)

        frame = tk.Frame(page, bg=BG)
        frame.pack(fill="both", expand=True, padx=30, pady=(0, 20))

        self.movies_tree = ttk.Treeview(frame, columns=("code", "title"),
                                        show="headings", selectmode="browse")
        self.movies_tree.heading("code",  text="Код")
        self.movies_tree.heading("title", text="Название фильма")
        self.movies_tree.column("code",  width=100, anchor="center")
        self.movies_tree.column("title", width=500)

        sb = ttk.Scrollbar(frame, orient="vertical", command=self.movies_tree.yview)
        self.movies_tree.configure(yscrollcommand=sb.set)
        self.movies_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self._refresh_movies()
        return page

    def _refresh_movies(self):
        self.movies_tree.delete(*self.movies_tree.get_children())
        for code, title in get_movies().items():
            self.movies_tree.insert("", "end", iid=str(code), values=(str(code), str(title)))
        if "movies_count" in self.card_vars:
            self.card_vars["movies_count"].set(str(len(get_movies())))

    def _add_movie(self):
        win = self._dialog("Добавить фильм", 400, 240)
        tk.Label(win, text="Код фильма:", bg=BG2, fg=FG,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=20, pady=(16, 2))
        code_e = self._entry(win)
        code_e.pack(fill="x", padx=20)
        tk.Label(win, text="Название:", bg=BG2, fg=FG,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=20, pady=(10, 2))
        title_e = self._entry(win)
        title_e.pack(fill="x", padx=20)

        def save():
            code  = code_e.get().strip()
            title = title_e.get().strip()
            if not code or not title:
                messagebox.showwarning("Ошибка", "Заполни все поля.", parent=win)
                return
            app_data["movies"][code] = title
            save_data(app_data)
            self._refresh_movies()
            self.log(f"Добавлен фильм: [{code}] {title}", "SUCCESS")
            win.destroy()

        self._btn(win, "Сохранить", GREEN, save).pack(pady=16)

    def _del_movie(self):
        sel = self.movies_tree.selection()
        if not sel:
            messagebox.showwarning("Внимание", "Выбери фильм для удаления.")
            return
        code  = sel[0]  # iid = точная строка кода
        title = app_data["movies"].get(code, "???")
        if messagebox.askyesno("Удалить", f"Удалить «{title}» (код: {code})?"):
            del app_data["movies"][code]
            save_data(app_data)
            self._refresh_movies()
            self.log(f"Удалён фильм: [{code}] {title}", "WARN")

    # ── СПОНСОРЫ ──────────────────────────────────────────────
    def _build_sponsors(self, parent):
        page = tk.Frame(parent, bg=BG)

        hdr = tk.Frame(page, bg=BG)
        hdr.pack(fill="x", padx=30, pady=(28, 16))
        tk.Label(hdr, text="Спонсоры", font=("Segoe UI", 20, "bold"),
                 bg=BG, fg=FG).pack(side="left")
        bf = tk.Frame(hdr, bg=BG)
        bf.pack(side="right")
        self._btn(bf, "+ Добавить", GREEN, self._add_sponsor).pack(side="left", padx=4)
        self._btn(bf, "✕ Удалить",  RED,   self._del_sponsor).pack(side="left", padx=4)

        frame = tk.Frame(page, bg=BG)
        frame.pack(fill="both", expand=True, padx=30, pady=(0, 20))

        self.sponsors_tree = ttk.Treeview(frame, columns=("text", "url"),
                                          show="headings", selectmode="browse")
        self.sponsors_tree.heading("text", text="Название канала")
        self.sponsors_tree.heading("url",  text="Ссылка")
        self.sponsors_tree.column("text", width=200)
        self.sponsors_tree.column("url",  width=400)

        sb = ttk.Scrollbar(frame, orient="vertical", command=self.sponsors_tree.yview)
        self.sponsors_tree.configure(yscrollcommand=sb.set)
        self.sponsors_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self._refresh_sponsors()
        return page

    def _refresh_sponsors(self):
        self.sponsors_tree.delete(*self.sponsors_tree.get_children())
        for s in get_sponsors():
            self.sponsors_tree.insert("", "end", iid=s["id"],
                                      values=(s["text"], s["url"]))

    def _add_sponsor(self):
        win = self._dialog("Добавить спонсора", 420, 240)
        tk.Label(win, text="Название канала:", bg=BG2, fg=FG,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=20, pady=(16, 2))
        name_e = self._entry(win)
        name_e.pack(fill="x", padx=20)
        tk.Label(win, text="Ссылка (https://t.me/...):", bg=BG2, fg=FG,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=20, pady=(10, 2))
        url_e = self._entry(win)
        url_e.pack(fill="x", padx=20)

        def save():
            name = name_e.get().strip()
            url  = url_e.get().strip()
            if not name or not url:
                messagebox.showwarning("Ошибка", "Заполни все поля.", parent=win)
                return
            new_id = f"sponsor_{int(datetime.now().timestamp())}"
            app_data["sponsors"].append({"id": new_id, "text": name, "url": url})
            save_data(app_data)
            self._refresh_sponsors()
            self.log(f"Добавлен спонсор: {name} ({url})", "SUCCESS")
            win.destroy()

        self._btn(win, "Сохранить", GREEN, save).pack(pady=16)

    def _del_sponsor(self):
        sel = self.sponsors_tree.selection()
        if not sel:
            messagebox.showwarning("Внимание", "Выбери спонсора для удаления.")
            return
        sid     = sel[0]
        sponsor = next((s for s in get_sponsors() if s["id"] == sid), None)
        if sponsor and messagebox.askyesno("Удалить", f"Удалить спонсора «{sponsor['text']}»?"):
            app_data["sponsors"] = [s for s in app_data["sponsors"] if s["id"] != sid]
            save_data(app_data)
            self._refresh_sponsors()
            self.log(f"Удалён спонсор: {sponsor['text']}", "WARN")

    # ── ЛОГИ ──────────────────────────────────────────────────
    def _build_logs(self, parent):
        page = tk.Frame(parent, bg=BG)

        hdr = tk.Frame(page, bg=BG)
        hdr.pack(fill="x", padx=30, pady=(28, 16))
        tk.Label(hdr, text="Лог событий", font=("Segoe UI", 20, "bold"),
                 bg=BG, fg=FG).pack(side="left")
        self._btn(hdr, "Очистить", FG2, self._clear_log).pack(side="right")

        self.log_box = scrolledtext.ScrolledText(
            page, font=("Consolas", 10), bg=BG3, fg=FG,
            insertbackground=FG, relief="flat", state="disabled",
            wrap="word", bd=0, padx=14, pady=12
        )
        self.log_box.pack(fill="both", expand=True, padx=30, pady=(0, 20))
        self.log_box.tag_config("INFO",    foreground=BLUE)
        self.log_box.tag_config("SUCCESS", foreground=GREEN)
        self.log_box.tag_config("ERROR",   foreground=RED)
        self.log_box.tag_config("WARN",    foreground=YELLOW)
        self.log_box.tag_config("TIME",    foreground="#444444")

        return page

    def _clear_log(self):
        self.log_box.config(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.config(state="disabled")

    # ── ОБНОВЛЕНИЯ ────────────────────────────────────────────
    def check_updates_on_start(self):
        """Тихая проверка при запуске — в фоновом потоке."""
        def _check():
            self.log("Проверка обновлений...", "INFO")
            latest, url = check_for_updates()
            if latest is None:
                self.log("Нет подключения или репозиторий не найден.", "WARN")
                return
            if version_tuple(latest) > version_tuple(VERSION):
                self.log(f"Доступна новая версия: v{latest}", "SUCCESS")
                self.after(0, lambda: UpdateWindow(self, latest, url))
            else:
                self.log(f"Версия актуальна (v{VERSION}).", "INFO")

        threading.Thread(target=_check, daemon=True).start()

    def _manual_check_update(self):
        """Ручная проверка по кнопке."""
        self._nav("logs")
        def _check():
            self.log("Проверка обновлений...", "INFO")
            latest, url = check_for_updates()
            if latest is None:
                self.log("Не удалось проверить. Нет интернета или репозиторий недоступен.", "ERROR")
                return
            if version_tuple(latest) > version_tuple(VERSION):
                self.log(f"Найдена новая версия: v{latest}!", "SUCCESS")
                self.after(0, lambda: UpdateWindow(self, latest, url))
            else:
                self.log(f"У тебя актуальная версия (v{VERSION}).", "SUCCESS")

        threading.Thread(target=_check, daemon=True).start()

    # ── ХЕЛПЕРЫ ───────────────────────────────────────────────
    def _btn(self, parent, text, color, cmd):
        return tk.Button(
            parent, text=text, command=cmd,
            font=("Segoe UI", 10), bg=BG3, fg=color,
            activebackground=BG2, activeforeground=color,
            relief="flat", bd=0, cursor="hand2",
            padx=14, pady=7
        )

    def _entry(self, parent):
        e = tk.Entry(parent, font=("Segoe UI", 11),
                     bg=BG3, fg=FG, insertbackground=FG,
                     relief="flat", bd=0)
        e.config(highlightthickness=1,
                 highlightbackground=BORDER,
                 highlightcolor=ACCENT)
        return e

    def _dialog(self, title, w=400, h=260):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry(f"{w}x{h}")
        win.configure(bg=BG2)
        win.resizable(False, False)
        win.grab_set()
        tk.Label(win, text=title, font=("Segoe UI", 14, "bold"),
                 bg=BG2, fg=FG).pack(padx=20, pady=(20, 0), anchor="w")
        tk.Frame(win, bg=BORDER, height=1).pack(fill="x", padx=20, pady=10)
        return win

    def set_status(self, running: bool):
        color = GREEN if running else RED
        text  = "  Работает" if running else "  Остановлен"
        self.status_dot.config(fg=color)
        self.status_label.config(text=text, fg=color if running else FG2)

    def log(self, text: str, level: str = "INFO"):
        def _w():
            self.log_box.config(state="normal")
            t = datetime.now().strftime("%H:%M:%S")
            self.log_box.insert("end", f"[{t}]  ", "TIME")
            self.log_box.insert("end", f"{text}\n", level)
            self.log_box.see("end")
            self.log_box.config(state="disabled")
        self.after(0, _w)

    def update_stats(self):
        def _u():
            self.card_vars["total_users"].set(str(len(stats["total_users"])))
            self.card_vars["active_today"].set(str(len(stats["active_today"])))
            self.card_vars["codes_found"].set(str(stats["codes_found"]))
            self.card_vars["codes_wrong"].set(str(stats["codes_wrong"]))
            self.card_vars["subscriptions"].set(str(stats["subscriptions"]))
            self.card_vars["movies_count"].set(str(len(get_movies())))
        self.after(0, _u)

    def _update_uptime(self):
        delta = datetime.now() - stats["start_time"]
        h, rem = divmod(int(delta.total_seconds()), 3600)
        m, s   = divmod(rem, 60)
        self.uptime_label.config(text=f"Uptime: {h:02d}:{m:02d}:{s:02d}")
        self.after(1000, self._update_uptime)


dashboard: Dashboard = None

# ==============================================================
# FSM
# ==============================================================
class UserState(StatesGroup):
    waiting_for_code = State()

# ==============================================================
# КЛАВИАТУРА
# ==============================================================
def build_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    for s in get_sponsors():
        buttons.append([InlineKeyboardButton(text=s["text"], url=s["url"])])
    buttons.append([
        InlineKeyboardButton(text="Проверить подписку", callback_data="check_subscription")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# ==============================================================
# ХЭНДЛЕРЫ
# ==============================================================
router = Router()

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    user = message.from_user
    stats["total_users"].add(user.id)
    stats["active_today"].add(user.id)
    dashboard.update_stats()
    dashboard.log(f"/start от {user.full_name} (id: {user.id})", "INFO")

    data = await state.get_data()

    if data.get("verified", False):
        await state.set_state(UserState.waiting_for_code)
        dashboard.log(f"{user.full_name} вернулся — уже верифицирован", "INFO")
        try:
            await message.answer_sticker(STICKER_WELCOME)
        except Exception:
            pass
        await message.answer(
            "👋 <b>Lucky Films — с возвращением!</b>\n\nВведи код фильма 🎬",
            parse_mode=ParseMode.HTML,
        )
        return

    try:
        await message.answer_sticker(STICKER_WELCOME)
    except Exception:
        pass

    count = len(get_sponsors())
    await message.answer(
        "🎬 <b>Lucky Films</b>\n\n"
        "Введи код — получи фильм.\n\n"
        f"Для доступа подпишись на <b>{count}</b> канала.\n\n"
        "Нажми на каждый канал и подпишись.\n"
        "Когда готово — нажми <b>Проверить подписку</b>.",
        parse_mode=ParseMode.HTML,
        reply_markup=build_keyboard(),
    )

@router.callback_query(F.data == "check_subscription")
async def check_subscription(callback: CallbackQuery, state: FSMContext):
    user = callback.from_user

    stats["subscriptions"] += 1
    dashboard.update_stats()
    dashboard.log(f"{user.full_name} прошёл проверку подписки", "SUCCESS")

    await state.update_data(verified=True)
    await state.set_state(UserState.waiting_for_code)

    try:
        await callback.message.answer_sticker(STICKER_SUBSCRIBED)
    except Exception:
        pass

    await callback.message.edit_text(
        "✅ <b>Lucky Films — доступ открыт!</b>\n\nВведи код фильма 🎬",
        parse_mode=ParseMode.HTML,
    )
    await callback.answer()

@router.message(UserState.waiting_for_code)
async def process_movie_code(message: Message, state: FSMContext):
    user  = message.from_user
    code  = message.text.strip() if message.text else ""
    movie = get_movies().get(code)

    if movie:
        stats["codes_found"] += 1
        dashboard.update_stats()
        dashboard.log(f"{user.full_name} нашёл «{code}» — {movie}", "SUCCESS")
        try:
            await message.answer_sticker(STICKER_MOVIE_FOUND)
        except Exception:
            pass
        await message.answer(
            f"🎬 <b>Фильм найден!</b>\n\n{movie}\n\n🍿 Приятного просмотра!\nВведи другой код или нажми /start.",
            parse_mode=ParseMode.HTML,
        )
    else:
        stats["codes_wrong"] += 1
        dashboard.update_stats()
        dashboard.log(f"{user.full_name} неверный код «{code}»", "ERROR")
        try:
            await message.answer_sticker(STICKER_ERROR)
        except Exception:
            pass
        await message.answer(
            "❌ <b>Неверный код.</b>\n\nПроверь и попробуй снова.\nКоды публикуются в описаниях видео.",
            parse_mode=ParseMode.HTML,
        )

@router.message()
async def unknown_message(message: Message, state: FSMContext):
    user = message.from_user
    current_state = await state.get_state()
    dashboard.log(f"{user.full_name}: «{message.text}»", "WARN")
    if current_state == UserState.waiting_for_code:
        await message.answer("🎬 Введи код фильма цифрами.")
    else:
        await message.answer("👋 Нажми /start, чтобы начать.")

# ==============================================================
# ЗАПУСК БОТА
# ==============================================================
def run_bot(token: str):
    async def _main():
        bot = Bot(token=token)
        dp  = Dispatcher(storage=MemoryStorage())
        dp.include_router(router)
        dashboard.after(0, lambda: dashboard.set_status(True))
        dashboard.log("Бот успешно запущен!", "SUCCESS")
        await dp.start_polling(bot)
    asyncio.run(_main())

# ==============================================================
# ТОЧКА ВХОДА
# ==============================================================
if __name__ == "__main__":
    token     = load_token()
    dashboard = Dashboard()

    if not token:
        dashboard.log("ОШИБКА: токен не найден в config.txt", "ERROR")
        dashboard.log("Создай config.txt рядом с exe: BOT_TOKEN=твой_токен", "WARN")
    else:
        dashboard.log("Токен загружен из config.txt", "INFO")
        dashboard.log("Запуск бота...", "INFO")
        threading.Thread(target=run_bot, args=(token,), daemon=True).start()

    # Проверка обновлений при старте (через 2 сек чтобы окно успело открыться)
    dashboard.after(2000, dashboard.check_updates_on_start)
    dashboard.mainloop()
