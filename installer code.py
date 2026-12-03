#!/usr/bin/env python3
"""
Установщик с резервным копированием и откатом (GUI + CLI).

Структура рядом со скриптом (или внутри бинарника при сборке PyInstaller):
    payload/
        resources.assets
        resources.assets.resS
        StreamingAssets/...

Запуск:
    installer                       -> графический интерфейс
    installer install|uninstall     -> консольный режим
    installer --path "D:/G/G_Data"  -> GUI с предзаполненным путём
    installer --cli                 -> консольное меню
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import sys
import threading
from pathlib import Path

# ---------------- НАСТРОЙКИ ----------------
APP_TITLE = "Установник локалізації"
GAME_NAME = "Hollow Knight Silksong"  # часть имени папки игры в steamapps/common (пусто = любая Unity-игра)
# Пути относительно <Игра>_Data; те же пути должны быть внутри payload/
ITEMS = [
    "resources.assets",
    "resources.assets.resS",
    "StreamingAssets/aa/StandaloneWindows64/fonts_assets_english.bundle",
]
BACKUP_DIR_NAME = ".mod_backup"
MANIFEST_NAME = "manifest.json"
# -------------------------------------------


class InstallerError(Exception):
    pass


class Ctx:
    """Контекст операції: лог та прогрес."""

    def __init__(self, log=print, progress=None):
        self.log = log
        self._progress = progress
        self.total = 0
        self.done = 0
        self.skip_space_check = False

    def add_total(self, n: int):
        self.total += n

    def advance(self, n: int):
        self.done += n
        if self._progress:
            self._progress(self.done, self.total)


def fmt_size(n: int) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024


def resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / rel


# ---------- поиск игры ----------

def steam_roots():
    roots = []
    if sys.platform == "win32":
        try:
            import winreg
            for hive, key, name in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        roots.append(Path(winreg.QueryValueEx(k, name)[0]))
                except OSError:
                    pass
        except ImportError:
            pass
        roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    else:
        home = Path.home()
        roots += [home / ".steam/steam", home / ".local/share/Steam",
                  home / "Library/Application Support/Steam"]
    return [r for r in roots if r.exists()]


def steam_libraries():
    libs = []
    for root in steam_roots():
        libs.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
    seen, uniq = set(), []
    for lib in libs:
        if lib not in seen and lib.exists():
            seen.add(lib)
            uniq.append(lib)
    return uniq


def find_data_dirs():
    found = []
    for lib in steam_libraries():
        common = lib / "steamapps" / "common"
        if not common.is_dir():
            continue
        for game in common.iterdir():
            if not game.is_dir():
                continue
            if GAME_NAME and GAME_NAME.lower() not in game.name.lower():
                continue
            for sub in game.iterdir():
                if sub.is_dir() and sub.name.endswith("_Data") and (sub / "resources.assets").exists():
                    found.append(sub)
    return found


def is_data_dir(p: Path) -> bool:
    return p.is_dir() and (p / "resources.assets").exists()


def normalize_path(p: Path) -> Path:
    """Якщо вибрано корінь — спуск до *_Data"""
    if is_data_dir(p):
        return p
    if p.is_dir():
        for sub in p.iterdir():
            if sub.is_dir() and sub.name.endswith("_Data") and is_data_dir(sub):
                return sub
    return p


def is_installed(data_dir: Path) -> bool:
    return (data_dir / BACKUP_DIR_NAME / MANIFEST_NAME).exists()


# ---------- файловые операции ----------

BIG = 50 * 1024 * 1024


def copy_file(src: Path, dst: Path, ctx: Ctx):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            while chunk := fi.read(8 * 1024 * 1024):
                fo.write(chunk)
                ctx.advance(len(chunk))
        shutil.copystat(src, tmp)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def copy_tree(src: Path, dst: Path, ctx: Ctx):
    dst.mkdir(parents=True, exist_ok=True)
    for root, _dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            copy_file(Path(root) / f, dst / rel / f, ctx)


def copy_any(src: Path, dst: Path, ctx: Ctx):
    if src.is_dir():
        copy_tree(src, dst, ctx)
    else:
        copy_file(src, dst, ctx)


def remove_path(p: Path):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif p.exists() or p.is_symlink():
        p.unlink()


def size_of(p: Path) -> int:
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


# ---------- install / restore ----------

def install(data_dir: Path, ctx: Ctx):
    payload = resource_path("payload")
    if not payload.is_dir():
        raise InstallerError(f"Не знайдено папку payload: {payload}")

    items = [n for n in ITEMS if (payload / n).exists()]
    if not items:
        raise InstallerError("У payload немає файлів для заміни!")

    backup_dir = data_dir / BACKUP_DIR_NAME
    manifest_path = backup_dir / MANIFEST_NAME
    already = manifest_path.exists()

    originals = {n: size_of(data_dir / n) for n in items}
    backup_size = 0 if already else sum(originals.values())
    payload_size = sum(size_of(payload / n) for n in items)

    if not already:
        for n, sz in originals.items():
            ctx.log(f"Оригінал {n}: {fmt_size(sz)}")
        free = shutil.disk_usage(data_dir).free
        ctx.log(f"Для резервної копії потрібно {fmt_size(backup_size)}, вільного місця {fmt_size(free)}")
        if free < backup_size:
            if ctx.skip_space_check:
                ctx.log("На диску дуже тісно, але перевірку вимкнено — продовжу...")
            else:
                raise InstallerError(
                    f"Недостатньо місця для разервної копії( потрібно: {fmt_size(backup_size)}, "
                    f"вільно {fmt_size(free)} (диск {data_dir.anchor or data_dir}).\n"
                    "Якщо вільне місце визначається неправильно, увімкніть «Не перевіряти кількість вільного місця».")

    ctx.add_total(backup_size + payload_size)

    if already:
        ctx.log("Локалізацію вже встановлено! Оригінали на чіпаємо, файли оновлюються!")
    else:
        manifest = {"version": 1, "items": []}
        backup_dir.mkdir(exist_ok=True)
        try:
            for name in items:
                target = data_dir / name
                existed = target.exists()
                if existed:
                    ctx.log(f"Резервна копія: {name}")
                    copy_any(target, backup_dir / name, ctx)
                manifest["items"].append({"name": name, "existed": existed})
            # манифест пишем ДО замены — при сбое можно откатиться
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            shutil.rmtree(backup_dir, ignore_errors=True)
            raise InstallerError(f"Резервну копію не було створено, нічого не змінилося.\n{e}")

    try:
        for name in items:
            ctx.log(f"Установка: {name}")
            copy_any(payload / name, data_dir / name, ctx)
    except Exception as e:
        ctx.log(f"Помилка установкии: {e}. Повернення до ладу...")
        ctx.total = ctx.done = 0
        restore(data_dir, ctx)
        raise InstallerError(f"Установки не відбулося, усі зміни виправлені!\n{e}")

    ctx.log("Установку завершено :D")


def restore(data_dir: Path, ctx: Ctx) -> bool:
    backup_dir = data_dir / BACKUP_DIR_NAME
    manifest_path = backup_dir / MANIFEST_NAME
    if not manifest_path.exists():
        ctx.log("Резервну копію не знайдено — повертати нічого(")
        return False

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ctx.add_total(sum(size_of(backup_dir / it["name"]) for it in manifest["items"] if it["existed"]))

    for it in manifest["items"]:
        name, existed = it["name"], it["existed"]
        target = data_dir / name
        ctx.log(f"Відновлення: {name}")
        remove_path(target)
        if existed:
            src = backup_dir / name
            if not src.exists():
                ctx.log(f"  ! У резерві немає {name}. Перевірте цілісність гри в Steam.")
                continue
            copy_any(src, target, ctx)

    shutil.rmtree(backup_dir, ignore_errors=True)
    return True


def uninstall(data_dir: Path, ctx: Ctx):
    if restore(data_dir, ctx):
        ctx.log("Оригінали було повернено!")


# ---------- GUI ----------

def run_gui(initial_path: str | None = None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(APP_TITLE)
    root.minsize(620, 460)

    q: queue.Queue = queue.Queue()
    path_var = tk.StringVar(value=initial_path or "")
    status_var = tk.StringVar()
    busy = {"v": False}
    skip_var = tk.BooleanVar(value=False)

    frm = ttk.Frame(root, padding=12)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(0, weight=1)
    frm.rowconfigure(4, weight=1)


    ttk.Label(frm, text="Папка гри:").grid(row=0, column=0, sticky="w")

    row1 = ttk.Frame(frm)
    row1.grid(row=1, column=0, sticky="ew", pady=(2, 4))
    row1.columnconfigure(0, weight=1)
    combo = ttk.Combobox(row1, textvariable=path_var)
    combo.grid(row=0, column=0, sticky="ew")
    btn_browse = ttk.Button(row1, text="Огляд…")
    btn_browse.grid(row=0, column=1, padx=(6, 0))

    ttk.Label(frm, textvariable=status_var, font=("TkDefaultFont", 10, "bold")).grid(
        row=2, column=0, sticky="w", pady=(2, 8))

    chk = ttk.Checkbutton(frm, text="Не перевіряти вільне місце", variable=skip_var)
    chk.grid(row=3, column=0, sticky="w")

    row3 = ttk.Frame(frm)
    row3.grid(row=3, column=0, sticky="ew", pady=(24, 8))
    row3.columnconfigure((0, 1), weight=1)
    btn_install = ttk.Button(row3, text="Установити")
    btn_install.grid(row=0, column=0, sticky="ew", padx=(0, 4), ipady=4)
    btn_uninstall = ttk.Button(row3, text="Повернути все як було!!!")
    btn_uninstall.grid(row=0, column=1, sticky="ew", padx=(4, 0), ipady=4)

    log_frame = ttk.Frame(frm)
    log_frame.grid(row=4, column=0, sticky="nsew")
    log_frame.columnconfigure(0, weight=1)
    log_frame.rowconfigure(0, weight=1)
    log_text = tk.Text(log_frame, height=10, state="disabled", wrap="word")
    log_text.grid(row=0, column=0, sticky="nsew")
    sb = ttk.Scrollbar(log_frame, command=log_text.yview)
    sb.grid(row=0, column=1, sticky="ns")
    log_text["yscrollcommand"] = sb.set

    progress = ttk.Progressbar(frm, maximum=100)
    progress.grid(row=5, column=0, sticky="ew", pady=(8, 0))

    # --- helpers ---
    def append_log(msg: str):
        log_text.configure(state="normal")
        log_text.insert("end", msg + "\n")
        log_text.see("end")
        log_text.configure(state="disabled")

    def current_dir() -> Path | None:
        raw = path_var.get().strip().strip('"')
        if not raw:
            return None
        p = normalize_path(Path(raw))
        return p if is_data_dir(p) else None

    def refresh_status(*_):
        d = current_dir()
        if d is None:
            status_var.set("Вкажіть шлях до папки з грою")
        elif is_installed(d):
            status_var.set("Статус: локалізацію встановлено :D")
        else:
            status_var.set("Статус: локалізацію не встановлено")
        set_buttons()

    def set_buttons():
        d = current_dir()
        ok = d is not None and not busy["v"]
        btn_install.configure(state="normal" if ok else "disabled")
        btn_uninstall.configure(state="normal" if ok and is_installed(d) else "disabled")
        btn_browse.configure(state="disabled" if busy["v"] else "normal")
        combo.configure(state="disabled" if busy["v"] else "normal")
        chk.configure(state="disabled" if busy["v"] else "normal")

    def browse():
        chosen = filedialog.askdirectory(title="Виберіть папку гри")
        if chosen:
            path_var.set(str(normalize_path(Path(chosen))))

    def start(fn, title):
        d = current_dir()
        if d is None or busy["v"]:
            return
        busy["v"] = True
        progress["value"] = 0
        set_buttons()
        append_log(f"=== {title}: {d} ===")

        def worker():
            ctx = Ctx(
                log=lambda m: q.put(("log", m)),
                progress=lambda done, total: q.put(("progress", done, total)),
            )
            ctx.skip_space_check = skip_var.get()
            try:
                fn(d, ctx)
                q.put(("done", title))
            except InstallerError as e:
                q.put(("error", str(e)))
            except Exception as e:  # noqa: BLE001
                q.put(("error", f"Невідома помилка: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def on_install():
        start(install, "Установка")

    def on_uninstall():
        if messagebox.askyesno(APP_TITLE, "Повернути оригінали та видалити локалізацію?"):
            start(uninstall, "Видалення...")

    def poll():
        try:
            while True:
                msg = q.get_nowait()
                kind = msg[0]
                if kind == "log":
                    append_log(msg[1])
                elif kind == "progress":
                    _, done, total = msg
                    progress["value"] = (done * 100 / total) if total else 0
                elif kind == "detected":
                    paths = [str(p) for p in msg[1]]
                    combo["values"] = paths
                    if paths and not path_var.get():
                        path_var.set(paths[0])
                        append_log(f"Знайдено гру: {paths[0]}")
                    elif not paths and not path_var.get():
                        append_log("Steam-гру не знайдено, таке буває. Вкажіть шлях власноруч")
                elif kind == "done":
                    progress["value"] = 100
                    busy["v"] = False
                    refresh_status()
                    messagebox.showinfo(APP_TITLE, f"{msg[1]} завершено.")
                elif kind == "error":
                    busy["v"] = False
                    refresh_status()
                    append_log("ПОМИЛКА: " + msg[1])
                    messagebox.showerror(APP_TITLE, msg[1])
        except queue.Empty:
            pass
        root.after(100, poll)

    def on_close():
        if busy["v"] and not messagebox.askyesno(
                APP_TITLE, "Операція все ще триває. Переривання процесу може залишити "
                           "файли неповними. Усе одно закрити?"):
            return
        root.destroy()

    btn_browse.configure(command=browse)
    btn_install.configure(command=on_install)
    btn_uninstall.configure(command=on_uninstall)
    path_var.trace_add("write", refresh_status)
    combo.bind("<<ComboboxSelected>>", refresh_status)
    root.protocol("WM_DELETE_WINDOW", on_close)

    refresh_status()
    append_log("Пошук гри в Steam…")
    threading.Thread(target=lambda: q.put(("detected", find_data_dirs())), daemon=True).start()
    poll()
    root.mainloop()


# ---------- CLI ----------

def cli_choose_target(cli_path: str | None) -> Path:
    if cli_path:
        target = normalize_path(Path(cli_path))
    else:
        candidates = find_data_dirs()
        target = None
        if len(candidates) == 1:
            print(f"Знайдено гру: {candidates[0]}")
            if input("Використовувати цей шлях? [Y/n]: ").strip().lower() in ("", "y", "д", "yes"):
                target = candidates[0]
        elif len(candidates) > 1:
            print("Знайдено декілька варіантів:")
            for i, c in enumerate(candidates, 1):
                print(f"  {i}. {c}")
            print("  0. Вказати власноруч")
            sel = input("Вибір: ").strip()
            if sel.isdigit() and 1 <= int(sel) <= len(candidates):
                target = candidates[int(sel) - 1]
        if target is None:
            raw = input("Уведіть шлях до папки гри: ").strip().strip('"')
            if not raw:
                raise InstallerError("Шлях не вибрано!")
            target = normalize_path(Path(raw))
    if not is_data_dir(target):
        raise InstallerError(f"В '{target}' не знайдено resources.assets.")
    return target


def run_cli(action: str | None, path: str | None, skip_space: bool = False):
    if not action:
        print("1. Установити\n2. Видалити та повернути все")
        action = {"1": "install", "2": "uninstall"}.get(input("Выбор: ").strip())
        if not action:
            raise InstallerError("Відміна")

    data_dir = cli_choose_target(path)
    print(f"Папка: {data_dir}\n")

    def prog(done, total):
        if total:
            print(f"\r  {done * 100 // total}%", end="", flush=True)

    ctx = Ctx(log=lambda m: print("\n" + m if ctx.done and ctx.done < ctx.total else m), progress=prog)
    ctx.skip_space_check = skip_space
    (install if action == "install" else uninstall)(data_dir, ctx)
    print()


def main():
    ap = argparse.ArgumentParser(description=APP_TITLE)
    ap.add_argument("action", nargs="?", choices=["install", "uninstall"])
    ap.add_argument("--path", help="путь к папке игры или *_Data")
    ap.add_argument("--cli", action="store_true", help="консольний режим")
    ap.add_argument("--skip-space-check", action="store_true", help="не перевіряти вільне місце")
    args = ap.parse_args()

    if not args.action and not args.cli:
        try:
            run_gui(args.path)
            return
        except ImportError:
            print("tkinter недоступний, запускаю консольний режим.")

    try:
        run_cli(args.action, args.path, args.skip_space_check)
    except InstallerError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
