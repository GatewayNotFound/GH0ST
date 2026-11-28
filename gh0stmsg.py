#!/usr/bin/env python3
import os
import sys
import io
import json
import hmac
import time
import zlib
import random
import hashlib
import secrets
import termios
import tty
import subprocess
import requests
from datetime import datetime, timezone
from PIL import Image, ImageDraw

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt, Confirm
from rich.text import Text
from rich.live import Live
from rich.align import Align
from rich import box

console = Console()
CONFIG_PATH = os.path.expanduser("~/.gh0stmsg.json")
BURN_LEDGER_PATH = os.path.expanduser("~/.gh0stmsg_burn_ledger.json")

TTL_UNREAD_SECONDS = 24 * 3600      # 24-hour expiration if unread
TTL_AFTER_READ_SECONDS = 10 * 3600  # 10-hour lifespan after first read

EN_TO_MORSE = {
    'A': '.-',    'B': '-...',  'C': '-.-.',  'D': '-..',   'E': '.',
    'F': '..-.',  'G': '--.',   'H': '....',  'I': '..',    'J': '.---',
    'K': '-.-',   'L': '.-..',  'M': '--',    'N': '-.',    'O': '---',
    'P': '.--.',  'Q': '--.-',  'R': '.-.',   'S': '...',   'T': '-',
    'U': '..-',   'V': '...-',  'W': '.--',   'X': '-..-',  'Y': '-.--',
    'Z': '--..',
    '0': '-----', '1': '.----', '2': '..---', '3': '...--', '4': '....-',
    '5': '.....', '6': '-....', '7': '--...', '8': '---..', '9': '----.',
    '.': '.-.-.-', ',': '--..--', '?': '..--..', '!': '-.-.--', '/': '-..-.',
    '(': '-.--.', ')': '-.--.-', '-': '-....-', ':': '---...',
    ' ': '/'
}

FA_TO_MORSE = {
    'ا': '.-',    'آ': '.-',    'ب': '-...',  'پ': '.--.',  'ت': '-',
    'ث': '-.-.',  'ج': '.---',  'چ': '---.',  'ح': '....',  'خ': '-..-',
    'د': '-..',   'ذ': '...-',  'ر': '.-.',   'ز': '--..',  'ژ': '--.-',
    'س': '...',   'ش': '----',  'ص': '.-.-',  'ض': '..-.',  'ط': '..-',
    'ظ': '-.--',  'ع': '---',   'غ': '..--',  'ف': '..-.',  'ق': '--.-',
    'ک': '-.-',   'گ': '--.-.', 'ل': '.-..',  'م': '--',    'ن': '-.',
    'و': '.--',   'ه': '.',     'ی': '..',    'ي': '..',    'ئ': '..',
    '؟': '..--..', '،': '--..--', '؛': '-.-.-.',
    '0': '-----', '1': '.----', '2': '..---', '3': '...--', '4': '....-',
    '5': '.....', '6': '-....', '7': '--...', '8': '---..', '9': '----.',
    '.': '.-.-.-', ',': '--..--', '?': '..--..', '!': '-.-.--', '/': '-..-.',
    '(': '-.--.', ')': '-.--.-', '-': '-....-', ':': '---...',
    ' ': '/'
}

MORSE_TO_EN = {}
for k, v in EN_TO_MORSE.items():
    if v not in MORSE_TO_EN:
        MORSE_TO_EN[v] = k

MORSE_TO_FA = {}
for k, v in FA_TO_MORSE.items():
    if v not in MORSE_TO_FA:
        MORSE_TO_FA[v] = k


def _read_keypress() -> str:
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == '\x1b':
            seq = sys.stdin.read(2)
            if seq == '[A':
                return 'UP'
            elif seq == '[B':
                return 'DOWN'
            elif seq == '[C':
                return 'RIGHT'
            elif seq == '[D':
                return 'LEFT'
            return 'ESC'
        elif ch in ('\r', '\n'):
            return 'ENTER'
        elif ch == '\x03':
            raise KeyboardInterrupt
        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def interactive_arrow_menu(
    title: str,
    subtitle: str,
    options: list[tuple[str, str, str]],
    footer_hint: str = "Use [↑/↓] Arrow Keys to navigate • [Enter] to select • [q] to go back/exit"
) -> str:
    if not sys.stdin.isatty():
        return options[0][0]

    selected_idx = 0

    def build_view():
        header = Panel(
            f"[bold cyan]{title}[/bold cyan]\n[dim]{subtitle}[/dim]",
            box=box.DOUBLE_EDGE,
            border_style="cyan",
            padding=(0, 2)
        )

        tbl = Table(
            box=box.ROUNDED,
            show_header=True,
            header_style="bold magenta",
            border_style="bright_blue",
            expand=True
        )
        tbl.add_column("", width=4, justify="center")
        tbl.add_column("Option", style="bold white", ratio=3)
        tbl.add_column("Info / Status", style="dim", ratio=2, justify="right")

        for idx, (key_id, label, status) in enumerate(options):
            if idx == selected_idx:
                pointer = "[bold bright_cyan]❯[/bold bright_cyan]"
                styled_label = f"[bold black on bright_cyan] {label} [/bold black on bright_cyan]"
                styled_status = f"[bold bright_yellow]{status}[/bold bright_yellow]" if status else ""
            else:
                pointer = " "
                styled_label = f"[white]{label}[/white]"
                styled_status = status
            tbl.add_row(pointer, styled_label, styled_status)

        footer = Text(f"  {footer_hint}", style="dim cyan")
        return Group(header, tbl, footer)

    console.clear()
    with Live(build_view(), console=console, auto_refresh=False, screen=True) as live:
        while True:
            key = _read_keypress()
            if key in ('UP', 'k', 'K'):
                selected_idx = (selected_idx - 1) % len(options)
                live.update(build_view(), refresh=True)
            elif key in ('DOWN', 'j', 'J'):
                selected_idx = (selected_idx + 1) % len(options)
                live.update(build_view(), refresh=True)
            elif key == 'ENTER':
                return options[selected_idx][0]
            elif key in ('q', 'Q', 'ESC'):
                return options[-1][0]
            else:
                for idx, (k_id, _, _) in enumerate(options):
                    if key.lower() == k_id.lower():
                        return k_id


def interactive_file_browser(start_dir: str = None, ext_filters: tuple[str, ...] = (".png",)) -> str:
    current_dir = os.path.abspath(start_dir or os.getcwd())
    selected_idx = 0
    ext_label = "/".join(e.upper() for e in ext_filters)

    def list_entries(directory: str):
        entries = []
        parent = os.path.dirname(directory)
        if parent != directory:
            entries.append(("DIR", ".. (Parent Directory)", parent, "Go up one level"))
        try:
            items = sorted(os.listdir(directory), key=lambda s: s.lower())
        except PermissionError:
            items = []

        dirs = []
        files = []
        for name in items:
            full_path = os.path.join(directory, name)
            try:
                if os.path.isdir(full_path):
                    dirs.append(("DIR", f"📁 {name}/", full_path, "Directory"))
                elif any(name.lower().endswith(ext) for ext in ext_filters):
                    size_kb = os.path.getsize(full_path) / 1024.0
                    files.append(("FILE", f"🖼️  {name}", full_path, f"{size_kb:.1f} KB"))
            except OSError:
                continue

        entries.extend(dirs)
        entries.extend(files)
        return entries

    entries = list_entries(current_dir)
    if not sys.stdin.isatty():
        return ""

    def build_view():
        header = Panel(
            f"[bold cyan]INTERACTIVE FILE BROWSER ({ext_label})[/bold cyan]\n"
            f"[dim]Current Path:[/dim] [bold yellow]{current_dir}[/bold yellow]",
            box=box.DOUBLE_EDGE,
            border_style="cyan",
            padding=(0, 2)
        )

        tbl = Table(
            box=box.ROUNDED,
            show_header=True,
            header_style="bold magenta",
            border_style="bright_blue",
            expand=True
        )
        tbl.add_column("", width=4, justify="center")
        tbl.add_column("Name", style="bold white", ratio=3)
        tbl.add_column("Type / Size", style="dim", ratio=1, justify="right")

        max_visible = max(12, console.size.height - 11)
        start_win = max(0, min(selected_idx - max_visible // 2, max(0, len(entries) - max_visible)))
        end_win = min(len(entries), start_win + max_visible)

        if not entries:
            tbl.add_row(" ", "[red]Empty or inaccessible directory[/red]", "")
        else:
            for idx in range(start_win, end_win):
                etype, label, _, meta = entries[idx]
                if idx == selected_idx:
                    pointer = "[bold bright_cyan]❯[/bold bright_cyan]"
                    styled_label = f"[bold black on bright_cyan] {label} [/bold black on bright_cyan]"
                    styled_meta = f"[bold bright_yellow]{meta}[/bold bright_yellow]"
                else:
                    pointer = " "
                    styled_label = f"[bright_blue]{label}[/bright_blue]" if etype == "DIR" else f"[green]{label}[/green]"
                    styled_meta = meta
                tbl.add_row(pointer, styled_label, styled_meta)

        footer = Text(
            "  Use [↑/↓] Move • [Enter/→] Open Dir or Select File • [Backspace/←] Parent Dir • [~] Home • [q/ESC] Cancel",
            style="dim cyan"
        )
        return Group(header, tbl, footer)

    console.clear()
    with Live(build_view(), console=console, auto_refresh=False, screen=True) as live:
        while True:
            key = _read_keypress()
            if key in ('UP', 'k', 'K') and entries:
                selected_idx = (selected_idx - 1) % len(entries)
                live.update(build_view(), refresh=True)
            elif key in ('DOWN', 'j', 'J') and entries:
                selected_idx = (selected_idx + 1) % len(entries)
                live.update(build_view(), refresh=True)
            elif key in ('LEFT', '\x7f', '\x08'):
                parent = os.path.dirname(current_dir)
                if parent != current_dir:
                    current_dir = parent
                    entries = list_entries(current_dir)
                    selected_idx = 0
                    live.update(build_view(), refresh=True)
            elif key == '~':
                current_dir = os.path.expanduser("~")
                entries = list_entries(current_dir)
                selected_idx = 0
                live.update(build_view(), refresh=True)
            elif key in ('ENTER', 'RIGHT') and entries:
                etype, _, full_path, _ = entries[selected_idx]
                if etype == "DIR":
                    current_dir = full_path
                    entries = list_entries(current_dir)
                    selected_idx = 0
                    live.update(build_view(), refresh=True)
                elif etype == "FILE":
                    return full_path
            elif key in ('q', 'Q', 'ESC'):
                return ""


def _pack_inline_blocks(blocks: list[dict]) -> bytes:
    out = bytearray()
    out.extend(len(blocks).to_bytes(2, "big"))
    for blk in blocks:
        if blk["type"] == "text":
            raw = blk["text"].encode("utf-8")
            out.append(1)
            out.extend(len(raw).to_bytes(4, "big"))
            out.extend(raw)
        elif blk["type"] == "image":
            name_raw = blk.get("name", "image.webp").encode("utf-8")[:240]
            img_raw = blk["data"]
            out.append(2)
            out.append(len(name_raw))
            out.extend(name_raw)
            out.extend(len(img_raw).to_bytes(4, "big"))
            out.extend(img_raw)
    return zlib.compress(bytes(out), level=6)


def _unpack_inline_blocks(packed_bytes: bytes) -> list[dict]:
    if not packed_bytes:
        return []
    raw = zlib.decompress(packed_bytes)
    mv = memoryview(raw)
    pos = 0
    count = int.from_bytes(mv[pos:pos + 2], "big")
    pos += 2
    blocks = []
    for _ in range(count):
        btype = mv[pos]
        pos += 1
        if btype == 1:
            tlen = int.from_bytes(mv[pos:pos + 4], "big")
            pos += 4
            txt = bytes(mv[pos:pos + tlen]).decode("utf-8", errors="ignore")
            pos += tlen
            blocks.append({"type": "text", "text": txt})
        elif btype == 2:
            nlen = mv[pos]
            pos += 1
            iname = bytes(mv[pos:pos + nlen]).decode("utf-8", errors="ignore")
            pos += nlen
            ilen = int.from_bytes(mv[pos:pos + 4], "big")
            pos += 4
            idata = bytes(mv[pos:pos + ilen])
            pos += ilen
            blocks.append({"type": "image", "name": iname or "image.webp", "data": idata})
    return blocks


def compose_inline_sequence() -> tuple[list[dict], str]:
    console.print(Panel(
        "[bold white]Inline Multi-Block Composer (Text + Inline Images Between Lines)[/bold white]\n"
        "[dim]• Type lines of text (Persian or English) and press [bold cyan]Enter[/bold cyan].\n"
        "• Type [bold yellow]/img[/bold yellow] (or [bold yellow]/image[/bold yellow]) on a new line to pick & insert an image right there, then keep typing!\n"
        "• Type [bold green]/end[/bold green] (or press [bold green]Ctrl+D[/bold green]) when done. Type [bold red]/cancel[/bold red] to abort.[/dim]",
        border_style="bright_cyan",
        box=box.ROUNDED
    ))

    blocks: list[dict] = []
    current_lines: list[str] = []
    line_num = 1
    img_counter = 0

    def flush_text():
        nonlocal current_lines
        if current_lines:
            txt = "\n".join(current_lines).strip()
            if txt:
                blocks.append({"type": "text", "text": txt})
            current_lines = []

    while True:
        try:
            line = input(f"  {line_num:02d} │ ")
        except EOFError:
            break

        cmd = line.strip().lower()
        if cmd in ("/end", "::send", ":wq"):
            break
        if cmd in ("/cancel", "/abort"):
            return [], ""

        if cmd in ("/img", "/image", "/pic"):
            flush_text()
            picked = interactive_file_browser(os.getcwd(), (".png", ".jpg", ".jpeg", ".webp", ".bmp"))
            console.clear()
            console.print(Panel(
                "[bold white]Inline Multi-Block Composer (Continuing...)[/bold white]\n"
                "[dim]• Type [bold yellow]/img[/bold yellow] to insert another image • Type [bold green]/end[/bold green] (or Ctrl+D) to finish.[/dim]",
                border_style="bright_cyan",
                box=box.ROUNDED
            ))
            if picked:
                try:
                    img_blob, img_name = prepare_attached_image_blob(picked, max_capacity_bytes=140_000)
                    img_counter += 1
                    blocks.append({"type": "image", "name": img_name, "data": img_blob})
                    console.print(f"  [bold green]✔ Inserted Image #{img_counter}: {img_name} ({len(img_blob)/1024:.1f} KB)[/bold green]")
                except Exception as e:
                    console.print(f"  [bold red]✖ Image skipped: {e}[/bold red]")
            else:
                console.print("  [yellow]Image selection cancelled; continuing text.[/yellow]")

            for b in blocks:
                if b["type"] == "text":
                    for l_i, l_txt in enumerate(b["text"].splitlines(), 1):
                        console.print(f"  [dim]{l_i:02d} │[/dim] {l_txt}")
                elif b["type"] == "image":
                    console.print(f"  [bold yellow]  [ 🖼️  Image: {b['name']} ]  [/bold yellow]")
            continue

        current_lines.append(line)
        line_num += 1

    flush_text()
    text_parts = [b["text"] for b in blocks if b["type"] == "text"]
    plain_summary = "\n".join(text_parts).strip()

    if blocks:
        img_cnt = sum(1 for b in blocks if b["type"] == "image")
        console.print(Panel(
            plain_summary or "[dim](Image-only message)[/dim]",
            title=f"Composed Sequence ({len(text_parts)} text block(s) • {img_cnt} inline image(s))",
            border_style="green",
            box=box.ROUNDED
        ))
    return blocks, plain_summary


def _read_sysfs_file(path: str) -> str:
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                val = f.read().strip()
                if val and val.lower() not in ("to be filled by o.e.m.", "default string", "none", "not specified"):
                    return val
    except PermissionError:
        try:
            out = subprocess.check_output(["sudo", "-n", "cat", path], stderr=subprocess.DEVNULL, text=True).strip()
            if out and out.lower() not in ("to be filled by o.e.m.", "default string", "none", "not specified"):
                return out
        except Exception:
            pass
    except Exception:
        pass
    return ""


def verify_bare_metal_hardware():
    try:
        proc = subprocess.run(
            ["systemd-detect-virt"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False
        )
        virt = (proc.stdout or "").strip().lower()
        if virt and virt != "none":
            raise RuntimeError(f"Execution inside virtual environment ({virt}) is blocked! Bare-metal hardware only.")
    except FileNotFoundError:
        pass

    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            if "hypervisor" in f.read().lower():
                raise RuntimeError("Virtual processor (Hypervisor) detected! Running inside a VM is not permitted.")
    except RuntimeError:
        raise
    except Exception:
        pass

    vm_signatures = ("vmware", "virtualbox", "qemu", "kvm", "bochs", "xen", "parallels", "hyper-v", "innotek")
    for dmi_file in ("sys_vendor", "board_vendor", "product_name", "bios_vendor"):
        val = _read_sysfs_file(f"/sys/class/dmi/id/{dmi_file}").lower()
        if any(sig in val for sig in vm_signatures):
            raise RuntimeError(f"Virtual hardware ({val}) detected! This software runs exclusively on a physical motherboard.")


def get_motherboard_fingerprint() -> tuple[str, dict]:
    verify_bare_metal_hardware()

    board_serial = _read_sysfs_file("/sys/class/dmi/id/board_serial")
    board_name = _read_sysfs_file("/sys/class/dmi/id/board_name")
    board_vendor = _read_sysfs_file("/sys/class/dmi/id/board_vendor")
    product_uuid = _read_sysfs_file("/sys/class/dmi/id/product_uuid")
    machine_id = _read_sysfs_file("/etc/machine-id")

    hw_details = {
        "vendor": board_vendor or "Unknown",
        "model": board_name or "Unknown",
        "serial": board_serial or "Restricted/Empty",
        "uuid": product_uuid or "Restricted/Empty",
    }

    if not board_serial and not product_uuid:
        raise RuntimeError("Physical motherboard serial not found! Run the application with sudo on bare-metal hardware.")

    raw_identity = f"MB_VENDOR={board_vendor}|MB_NAME={board_name}|MB_SERIAL={board_serial}|UUID={product_uuid}|MID={machine_id}"
    hw_hash = hashlib.sha256(raw_identity.encode("utf-8")).hexdigest().upper()
    return hw_hash, hw_details


def get_strict_online_utc_timestamp() -> int:
    try:
        resp = requests.head("https://api.telegram.org", timeout=8)
        date_str = resp.headers.get("Date")
        if date_str:
            from email.utils import parsedate_to_datetime
            return int(parsedate_to_datetime(date_str).timestamp())
    except Exception:
        pass
    raise ConnectionError("Online connection to time server is required to verify message expiration! Check your network.")


def load_json_file(path: str, default_val: dict) -> dict:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default_val


def save_json_file(path: str, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.chmod(path, 0o600)


def destroy_image_permanently(img_size: tuple[int, int], file_path: str = None, bot_token: str = None, chat_id: str = None, tg_msg_id: int = None) -> Image.Image:
    w, h = img_size
    random_bytes = os.urandom(w * h * 3)
    corrupted_img = Image.frombytes("RGB", (w, h), random_bytes)

    if file_path and os.path.exists(file_path):
        with open(file_path, "r+b") as f:
            length = os.path.getsize(file_path)
            for _ in range(3):
                f.seek(0)
                f.write(os.urandom(length))
                f.flush()
                os.fsync(f.fileno())
        corrupted_img.save(file_path, format="PNG")

    if bot_token and chat_id and tg_msg_id:
        try:
            requests.post(
                f"https://api.telegram.org/bot{bot_token}/deleteMessage",
                data={"chat_id": chat_id, "message_id": tg_msg_id},
                timeout=8
            )
        except Exception:
            pass

    return corrupted_img


def format_remaining_time(seconds: int) -> str:
    if seconds <= 0:
        return "Expired (00:00:00)"
    hrs = seconds // 3600
    mins = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hrs:02d}:{mins:02d}:{secs:02d}"


def detect_message_lang(text: str) -> str:
    for ch in text:
        if '\u0600' <= ch <= '\u06FF':
            return "FA"
    return "EN"


def text_to_morse(text: str, lang: str = "EN") -> str:
    mapping = FA_TO_MORSE if lang == "FA" else EN_TO_MORSE
    result = []
    for ch in text.upper():
        if ch in mapping:
            result.append(mapping[ch])
        elif ch == '\n':
            result.append('//')
    return ' '.join(result)


def morse_to_text(morse: str, lang: str = "EN") -> str:
    reverse_map = MORSE_TO_FA if lang == "FA" else MORSE_TO_EN
    lines = morse.strip().split(' // ')
    decoded_lines = []
    for line in lines:
        words = line.strip().split(' / ')
        decoded_words = []
        for word in words:
            chars = word.split(' ')
            decoded_chars = [reverse_map.get(c, '') for c in chars if c]
            decoded_words.append(''.join(decoded_chars))
        decoded_lines.append(' '.join(decoded_words))
    return '\n'.join(decoded_lines)


def prepare_attached_image_blob(image_path: str, max_capacity_bytes: int) -> tuple[bytes, str]:
    orig_name = os.path.basename(image_path)
    with Image.open(image_path) as im:
        im = im.convert("RGB")
        for max_dim in (420, 340, 280, 220, 180, 140):
            copy_im = im.copy()
            copy_im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            for q in (78, 65, 52, 40, 30):
                buf = io.BytesIO()
                copy_im.save(buf, format="WEBP", quality=q, method=4)
                raw = buf.getvalue()
                if len(raw) <= max_capacity_bytes:
                    return raw, orig_name
    raise ValueError("Selected image is too complex to fit inside the carrier canvas capacity.")


def render_ascii_preview(img: Image.Image, preview_w=52, preview_h=24) -> Text:
    thumb = img.resize((preview_w, preview_h), Image.Resampling.LANCZOS)
    pixels = thumb.load()
    art_text = Text()
    for y in range(0, preview_h, 2):
        for x in range(preview_w):
            r1, g1, b1 = pixels[x, y]
            r2, g2, b2 = pixels[x, min(y + 1, preview_h - 1)]
            art_text.append("▀", style=f"rgb({r1},{g1},{b1}) on rgb({r2},{g2},{b2})")
        art_text.append("\n")
    return art_text


def display_anti_camera_message(
    decoded_text: str,
    morse_code: str,
    remaining_str: str,
    attached_img_bytes: bytes = b"",
    attached_img_name: str = "",
    inline_blocks: list[dict] | None = None
):
    att_img = None
    if attached_img_bytes:
        try:
            att_img = Image.open(io.BytesIO(attached_img_bytes)).convert("RGB")
        except Exception:
            att_img = None

    menu_opts = [
        ("moire", "🌀 High-Frequency Moire Interference Mask (40s)", "Full multi-line text + inline images in one shield"),
        ("flash", "⚡ Flash-Word Rapid Shutter Mode", "Streams words rapidly across 6 cycles"),
    ]
    if att_img is not None:
        menu_opts.append(("save_att", f"💾 Export Copy of '{attached_img_name}' & View Shield", "Save PNG copy to disk then open 40s Moire Shield"))

    mode = interactive_arrow_menu(
        title="ANTI-CAMERA OPTICAL SHIELD",
        subtitle="Select shutter-modulation rendering mode" + (f" • Bound Image: {attached_img_name}" if att_img else ""),
        options=menu_opts,
        footer_hint="Use [↑/↓] Arrow Keys • [Enter] to start secure display"
    )

    if mode == "save_att" and att_img is not None:
        console.clear()
        safe_default = f"attached_{secrets.token_hex(3)}_{os.path.splitext(attached_img_name)[0]}.png"
        out_att_path = Prompt.ask("Save attached image as", default=safe_default).strip()
        att_img.save(out_att_path, format="PNG")
        console.print(f"[bold green]✔ Exported attached image to: {out_att_path}[/bold green]")
        time.sleep(0.8)
        mode = "moire"

    raw_lines = decoded_text.splitlines() if decoded_text else [""]
    msg_lines = [ln if ln.strip() else " " for ln in raw_lines]
    words = decoded_text.split() or [decoded_text]

    cycles = 6
    noise_chars = "░▒▓█╬╪╫┼"

    term_w = max(76, console.size.width - 4)
    longest_line = max((len(ln) for ln in msg_lines), default=24)

    thumb_preview = None
    prev_w = 0
    if att_img is not None:
        max_avail_h = max(12, (console.size.height - len(msg_lines) - 14) * 2)
        aspect = att_img.width / max(1, att_img.height)
        prev_w = min(max(44, longest_line + 8), term_w - 12, int(max_avail_h * aspect))
        prev_w = max(36, prev_w)
        prev_h = max(10, int(prev_w / max(0.2, aspect)))
        if prev_h > max_avail_h:
            prev_h = max_avail_h
            prev_w = max(32, int(prev_h * aspect))
        thumb_preview = render_ascii_preview(att_img, preview_w=prev_w, preview_h=prev_h)

    panel_width = min(term_w, max(80, longest_line + 26, prev_w + 14))
    bar_len = max(52, panel_width - 8)

    console.clear()
    if mode == "flash":
        console.print("[cyan]Streaming rapid word flashes (6 cycles - camera rolling shutter cannot capture the full text)...[/cyan]\n")
        with Live(console=console, refresh_per_second=12, screen=True) as live:
            for c in range(cycles):
                for idx, w in enumerate(words):
                    stripe = "".join(random.choice(noise_chars) for _ in range(bar_len))
                    max_pad = max(4, bar_len - len(w) - 8)
                    pad_left = " " * random.randint(2, max_pad)
                    color_fg = "bold bright_cyan" if idx % 2 == 0 else "bold bright_yellow"
                    bg_style = "on rgb(15,23,42)" if idx % 2 == 0 else "on rgb(30,10,35)"

                    frame = Text()
                    frame.append(f"{stripe}\n\n", style="dim red" if idx % 2 == 0 else "dim cyan")
                    frame.append(f"{pad_left}[ {w} ]\n", style=f"{color_fg} {bg_style}")
                    frame.append(f"\n{stripe[::-1]}", style="dim cyan" if idx % 2 == 0 else "dim red")

                    panel = Panel(
                        frame,
                        title=f"Word {idx + 1}/{len(words)} | Cycle {c + 1}/{cycles} | Expires: {remaining_str}",
                        border_style="bright_magenta" if idx % 2 == 0 else "bright_cyan",
                        width=panel_width,
                        padding=(1, 2)
                    )
                    live.update(Align.center(panel, vertical="middle"))
                    time.sleep(0.34)
    else:
        duration_sec = 40
        fps = 12
        total_ticks = duration_sec * fps
        console.print(f"[cyan]Rendering high-frequency Moire interference mask ({duration_sec} seconds)...[/cyan]\n")
        with Live(console=console, refresh_per_second=fps, screen=True) as live:
            for tick in range(total_ticks):
                sec_left = max(0, duration_sec - (tick // fps))
                bar1 = "".join(noise_chars[(i + tick) % len(noise_chars)] for i in range(bar_len))
                bar2 = "".join(noise_chars[(i - tick) % len(noise_chars)] for i in range(bar_len))
                fg = "bold bright_green on black" if tick % 2 == 0 else "bold bright_white on rgb(25,10,40)"

                frame = Text()
                frame.append(bar1 + "\n", style="red" if tick % 2 == 0 else "cyan")
                frame.append(bar2[::-1] + "\n\n", style="dim magenta" if tick % 2 == 0 else "dim blue")

                if inline_blocks:
                    seq_line_counter = 0
                    for blk in inline_blocks:
                        if blk["type"] == "text":
                            for ln in (blk["text"].splitlines() or [""]):
                                disp_ln = ln if ln.strip() else " "
                                side_noise = "▒░" if (tick + seq_line_counter) % 2 == 0 else "░▒"
                                frame.append(f"  {side_noise}  {disp_ln}  {side_noise[::-1]}\n", style=fg)
                                seq_line_counter += 1
                        elif blk["type"] == "image":
                            try:
                                b_img = Image.open(io.BytesIO(blk["data"])).convert("RGB")
                                b_prev = render_ascii_preview(b_img, preview_w=min(48, bar_len - 8), preview_h=14)
                                frame.append(f"\n  [ 🖼️  Inline Image: {blk.get('name', 'image')} ({b_img.width}x{b_img.height}) ]\n", style="bold bright_yellow")
                                for p_ln in b_prev.split("\n"):
                                    if p_ln.plain:
                                        frame.append("    ")
                                        frame.append_text(p_ln)
                                        frame.append("\n")
                                frame.append("\n")
                            except Exception:
                                frame.append(f"  [red][Inline image decode error: {blk.get('name')}][/red]\n")
                else:
                    for line_idx, ln in enumerate(msg_lines):
                        side_noise = "▒░" if (tick + line_idx) % 2 == 0 else "░▒"
                        frame.append(f"  {side_noise}  {ln}  {side_noise[::-1]}\n", style=fg)

                    if thumb_preview is not None:
                        frame.append(f"\n  [ 🖼️  Bound Image: {attached_img_name} ({att_img.width}x{att_img.height}) ]\n", style="bold bright_yellow")
                        for prev_line in thumb_preview.split("\n"):
                            if prev_line.plain:
                                frame.append("  ")
                                frame.append_text(prev_line)
                                frame.append("\n")

                frame.append("\n" + bar2 + "\n", style="cyan" if tick % 2 == 0 else "red")
                frame.append(bar1[::-1], style="dim blue" if tick % 2 == 0 else "dim magenta")

                sub_parts = [f"{len(msg_lines)} line{'s' if len(msg_lines) != 1 else ''}"]
                if inline_blocks:
                    img_n = sum(1 for b in inline_blocks if b["type"] == "image")
                    if img_n:
                        sub_parts.append(f"{img_n} inline image(s)")
                elif att_img is not None:
                    sub_parts.append(f"Image: {attached_img_name}")
                sub_parts.append("Optical Anti-Camera Lattice")

                panel = Panel(
                    frame,
                    title=f"Moire Shield ({sec_left:02d}s remaining) | Msg Expires: {remaining_str}",
                    subtitle=" • ".join(sub_parts),
                    border_style="yellow" if tick % 2 == 0 else "bright_cyan",
                    width=panel_width,
                    padding=(1, 2)
                )
                live.update(Align.center(panel, vertical="middle"))
                time.sleep(1.0 / fps)

    console.clear()
    console.print(Panel(
        f"[bold green]✔ Secure display completed and terminal buffer wiped.[/bold green]\n"
        f"[yellow]Time remaining until permanent image self-destruct: {remaining_str}[/yellow]",
        border_style="green"
    ))


def build_homophonic_table(seed_bytes: bytes):
    rng = random.Random(int.from_bytes(seed_bytes, "big"))
    pool = list(range(256))
    rng.shuffle(pool)

    weights = {'.': 64, '-': 64, ' ': 64, '/': 32}
    enc_map, dec_map = {}, {}
    cursor = 0
    for sym, count in weights.items():
        assigned = pool[cursor:cursor + count]
        enc_map[sym] = assigned
        for b in assigned:
            dec_map[b] = sym
        cursor += count
    return enc_map, dec_map


def homophonic_encode(morse_str: str, seed_bytes: bytes) -> bytes:
    enc_map, _ = build_homophonic_table(seed_bytes)
    rng = secrets.SystemRandom()

    homophonic_bytes = bytearray()
    for ch in morse_str:
        if ch in enc_map:
            homophonic_bytes.append(rng.choice(enc_map[ch]))

    cols = 17
    orig_len = len(homophonic_bytes)
    pad_len = (cols - (orig_len % cols)) % cols
    homophonic_bytes.extend(os.urandom(pad_len))
    rows = len(homophonic_bytes) // cols

    transposed = bytearray(len(homophonic_bytes))
    r, c = 0, 0
    visited = set()
    for i in range(len(homophonic_bytes)):
        while (r, c) in visited:
            c = (c + 1) % cols
            if c == 0:
                r = (r + 1) % rows
        visited.add((r, c))
        transposed[i] = homophonic_bytes[r * cols + c]
        r = (r + 1) % rows
        c = (c + 2) % cols

    return orig_len.to_bytes(2, "big") + bytes(transposed)


def homophonic_decode(cipher_blob: bytes, seed_bytes: bytes) -> str:
    _, dec_map = build_homophonic_table(seed_bytes)
    orig_len = int.from_bytes(cipher_blob[:2], "big")
    transposed = cipher_blob[2:]

    cols = 17
    rows = len(transposed) // cols
    restored = bytearray(len(transposed))

    r, c = 0, 0
    visited = set()
    for i in range(len(transposed)):
        while (r, c) in visited:
            c = (c + 1) % cols
            if c == 0:
                r = (r + 1) % rows
        visited.add((r, c))
        restored[r * cols + c] = transposed[i]
        r = (r + 1) % rows
        c = (c + 2) % cols

    return "".join(dec_map.get(b, "") for b in restored[:orig_len])


def derive_hw_bound_keys(passphrase: str, recipient_id: str, target_hw_hash: str, salt: bytes):
    bound_secret = f"{passphrase}::UID={recipient_id}::MB_HW={target_hw_hash.strip().upper()}".encode("utf-8")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA512(),
        length=128,
        salt=salt,
        iterations=300_000,
    )
    material = kdf.derive(bound_secret)
    return material[0:32], material[32:64], material[64:96], material[96:112], material[112:128]


def gh0st_hw_encrypt(
    raw_text: str,
    morse_str: str,
    passphrase: str,
    recipient_id: str,
    target_hw_hash: str,
    created_ts: int,
    lang: str = "EN",
    attached_img_bytes: bytes = b"",
    attached_img_name: str = "",
    inline_blocks: list[dict] | None = None
) -> bytes:
    salt = os.urandom(24)
    n1 = os.urandom(12)
    n2 = os.urandom(12)
    iv3 = os.urandom(16)
    msg_uuid = os.urandom(16)

    k_homo, k_chacha, k_aes_gcm, k_aes_ctr, k_hmac = derive_hw_bound_keys(
        passphrase, recipient_id, target_hw_hash, salt
    )

    h_encoded = homophonic_encode(morse_str, k_homo)
    lang_code = b"FA" if lang == "FA" else b"EN"
    exact_utf8_bytes = zlib.compress(raw_text.encode("utf-8"), level=6)

    packed_seq = _pack_inline_blocks(inline_blocks) if inline_blocks else b""
    att_name_bytes = attached_img_name.encode("utf-8")[:250]
    meta_block = (
        created_ts.to_bytes(8, "big")
        + msg_uuid
        + lang_code
        + len(h_encoded).to_bytes(2, "big")
        + len(exact_utf8_bytes).to_bytes(2, "big")
        + len(att_name_bytes).to_bytes(1, "big")
        + len(attached_img_bytes).to_bytes(4, "big")
        + len(packed_seq).to_bytes(4, "big")
    )
    padded = meta_block + h_encoded + exact_utf8_bytes + att_name_bytes + attached_img_bytes + packed_seq
    pad_target = ((len(padded) // 256) + 1) * 256
    padded += os.urandom(pad_target - len(padded))

    c1 = ChaCha20Poly1305(k_chacha).encrypt(n1, padded, salt)
    c2 = AESGCM(k_aes_gcm).encrypt(n2, c1, n1)

    cipher_ctr = Cipher(algorithms.AES(k_aes_ctr), modes.CTR(iv3))
    encryptor = cipher_ctr.encryptor()
    c3 = encryptor.update(c2) + encryptor.finalize()

    header = salt + n1 + n2 + iv3 + len(c3).to_bytes(4, "big")
    mac = hmac.new(k_hmac, header + c3, hashlib.sha512).digest()[:32]
    return header + mac + c3


def gh0st_hw_decrypt_with_ttl(
    blob: bytes,
    passphrase: str,
    recipient_id: str,
    local_hw_hash: str,
    now_ts: int,
    burn_ledger: dict,
    remote_read_times: dict
) -> tuple[str, dict]:
    if len(blob) < 100:
        raise ValueError("Invalid payload structure.")

    salt = blob[0:24]
    n1 = blob[24:36]
    n2 = blob[36:48]
    iv3 = blob[48:64]
    c3_len = int.from_bytes(blob[64:68], "big")
    mac_received = blob[68:100]
    c3 = blob[100:100 + c3_len]

    if len(c3) != c3_len:
        raise ValueError("Encrypted payload is corrupted.")

    k_homo, k_chacha, k_aes_gcm, k_aes_ctr, k_hmac = derive_hw_bound_keys(
        passphrase, recipient_id, local_hw_hash, salt
    )

    header = blob[0:68]
    mac_expected = hmac.new(k_hmac, header + c3, hashlib.sha512).digest()[:32]
    if not hmac.compare_digest(mac_received, mac_expected):
        raise ValueError("Access Denied! Motherboard serial, Chat ID, or Passphrase mismatch.")

    cipher_ctr = Cipher(algorithms.AES(k_aes_ctr), modes.CTR(iv3))
    decryptor = cipher_ctr.decryptor()
    c2 = decryptor.update(c3) + decryptor.finalize()

    c1 = AESGCM(k_aes_gcm).decrypt(n2, c2, n1)
    padded = ChaCha20Poly1305(k_chacha).decrypt(n1, c1, salt)

    created_ts = int.from_bytes(padded[0:8], "big")
    msg_uuid_hex = padded[8:24].hex()
    lang_tag = padded[24:26].decode("ascii", errors="ignore")
    lang = "FA" if lang_tag == "FA" else "EN"
    real_len = int.from_bytes(padded[26:28], "big")
    utf8_len = int.from_bytes(padded[28:30], "big")
    att_name_len = padded[30]
    att_data_len = int.from_bytes(padded[31:35], "big")
    seq_len = int.from_bytes(padded[35:39], "big") if len(padded) >= 39 else 0

    cursor = 39 if len(padded) >= 39 else 35
    h_encoded = padded[cursor:cursor + real_len]
    cursor += real_len
    exact_utf8_compressed = padded[cursor:cursor + utf8_len]
    cursor += utf8_len
    att_name = padded[cursor:cursor + att_name_len].decode("utf-8", errors="ignore")
    cursor += att_name_len
    att_bytes = padded[cursor:cursor + att_data_len] if att_data_len > 0 else b""
    cursor += att_data_len
    seq_bytes = padded[cursor:cursor + seq_len] if seq_len > 0 else b""

    hard_deadline = created_ts + TTL_UNREAD_SECONDS
    if now_ts >= hard_deadline:
        burn_ledger[msg_uuid_hex] = {"burned": True, "reason": "24H_UNREAD_EXPIRED"}
        save_json_file(BURN_LEDGER_PATH, burn_ledger)
        raise PermissionError("⏰ 24-Hour Expiration! This message was sent over 24 hours ago and has been destroyed.")

    record = burn_ledger.get(msg_uuid_hex, {})
    if record.get("burned"):
        raise PermissionError("🔥 This image has already self-destructed and is completely unreadable.")

    first_read_ts = record.get("first_read_ts") or remote_read_times.get(msg_uuid_hex) or remote_read_times.get(msg_uuid_hex[:12])
    is_first_open = False

    if first_read_ts is None:
        first_read_ts = now_ts
        is_first_open = True
        burn_ledger[msg_uuid_hex] = {
            "created_ts": created_ts,
            "first_read_ts": first_read_ts,
            "burned": False
        }
        save_json_file(BURN_LEDGER_PATH, burn_ledger)
    else:
        read_deadline = first_read_ts + TTL_AFTER_READ_SECONDS
        if now_ts >= read_deadline:
            burn_ledger[msg_uuid_hex] = {
                "created_ts": created_ts,
                "first_read_ts": first_read_ts,
                "burned": True,
                "reason": "10H_POST_READ_EXPIRED"
            }
            save_json_file(BURN_LEDGER_PATH, burn_ledger)
            raise PermissionError("🔥 10-Hour post-read limit expired! The image has now been destroyed.")

    effective_deadline = min(hard_deadline, first_read_ts + TTL_AFTER_READ_SECONDS)
    remaining_sec = max(0, effective_deadline - now_ts)

    morse_str = homophonic_decode(h_encoded, k_homo)
    try:
        exact_text = zlib.decompress(exact_utf8_compressed).decode("utf-8")
    except Exception:
        exact_text = morse_to_text(morse_str, lang)

    unpacked_blocks = _unpack_inline_blocks(seq_bytes) if seq_bytes else []
    status_info = {
        "msg_uuid": msg_uuid_hex,
        "is_first_open": is_first_open,
        "first_read_ts": first_read_ts,
        "remaining_sec": remaining_sec,
        "lang": lang,
        "exact_text": exact_text,
        "attached_img_bytes": att_bytes,
        "attached_img_name": att_name or "attachment.webp",
        "inline_blocks": unpacked_blocks
    }
    return morse_str, status_info


def _get_pixel_list(img: Image.Image) -> list:
    try:
        return list(img.get_flattened_data())
    except AttributeError:
        return list(img.getdata())


def generate_anti_camera_art(width=960, height=640) -> Image.Image:
    palettes = [
        [(10, 14, 28), (0, 255, 255), (255, 0, 85), (255, 230, 0), (0, 255, 136), (170, 0, 255)],
        [(18, 12, 24), (255, 0, 128), (0, 240, 255), (255, 255, 0), (50, 100, 255), (0, 255, 170)],
        [(12, 20, 32), (255, 50, 50), (50, 255, 220), (255, 210, 0), (0, 140, 255), (255, 0, 255)]
    ]
    palette = random.choice(palettes)
    img = Image.new("RGB", (width, height), palette[0])
    draw = ImageDraw.Draw(img, "RGBA")

    for _ in range(random.randint(60, 90)):
        color = (*random.choice(palette[1:]), random.randint(110, 230))
        shape_type = random.choice(["circle", "rect", "triangle", "arc"])
        x1, y1 = random.randint(-50, width), random.randint(-50, height)
        x2, y2 = x1 + random.randint(25, 200), y1 + random.randint(25, 200)

        if shape_type == "circle":
            draw.ellipse([x1, y1, x2, y2], fill=color)
        elif shape_type == "rect":
            draw.rounded_rectangle([x1, y1, x2, y2], radius=random.randint(4, 20), fill=color)
        elif shape_type == "triangle":
            draw.polygon([(x1, y1), (x2, y2), (random.randint(0, width), random.randint(0, height))], fill=color)
        elif shape_type == "arc":
            draw.arc([x1, y1, x2, y2], start=0, end=random.randint(100, 340), fill=color, width=random.randint(4, 10))

    step = random.choice([2, 3])
    for x in range(0, width, step):
        c_line = (255, 0, 60, 145) if (x // step) % 2 == 0 else (0, 255, 240, 145)
        draw.line([(x, 0), (x, height)], fill=c_line, width=1)

    for y in range(0, height, step):
        c_line = (0, 255, 120, 125) if (y // step) % 2 == 0 else (255, 0, 220, 125)
        draw.line([(0, y), (width, y)], fill=c_line, width=1)

    diag_step = random.choice([4, 5])
    for offset in range(-height, width, diag_step):
        draw.line([(offset, 0), (offset + height, height)], fill=(255, 255, 255, 95), width=1)
        draw.line([(offset + height, 0), (offset, height)], fill=(0, 0, 0, 95), width=1)

    rgb_img = img.convert("RGB")
    pixels = rgb_img.load()
    for y in range(height):
        for x in range(width):
            r, g, b = pixels[x, y]
            if (x + y) % 2 == 0:
                r = min(255, r + 38)
                b = max(0, b - 38)
            else:
                r = max(0, r - 38)
                g = min(255, g + 38)
            pixels[x, y] = (r, g, b)

    return rgb_img


def get_hw_chaos_indices(total_channels: int, passphrase: str, recipient_id: str, hw_hash: str) -> list[int]:
    seed_digest = hashlib.sha512(
        f"HW_CHAOS::{passphrase}::{recipient_id}::{hw_hash.strip().upper()}".encode("utf-8")
    ).digest()
    rng = random.Random(int.from_bytes(seed_digest[:16], "big"))
    indices = list(range(total_channels))
    rng.shuffle(indices)
    return indices


def embed_hw_lsb(img: Image.Image, payload: bytes, passphrase: str, recipient_id: str, target_hw_hash: str) -> Image.Image:
    bits = "".join(f"{byte:08b}" for byte in payload)
    pixels = _get_pixel_list(img)
    total_channels = len(pixels) * 3

    if len(bits) > total_channels:
        raise ValueError("Encrypted payload exceeds image carrier capacity!")

    flat_channels = []
    for r, g, b in pixels:
        flat_channels.extend([r, g, b])

    indices = get_hw_chaos_indices(total_channels, passphrase, recipient_id, target_hw_hash)

    for i, bit in enumerate(bits):
        ch_idx = indices[i]
        flat_channels[ch_idx] = (flat_channels[ch_idx] & ~1) | int(bit)

    new_pixels = [
        (flat_channels[i], flat_channels[i + 1], flat_channels[i + 2])
        for i in range(0, total_channels, 3)
    ]
    encoded_img = Image.new("RGB", img.size)
    encoded_img.putdata(new_pixels)
    return encoded_img


def extract_hw_lsb(img: Image.Image, passphrase: str, recipient_id: str, local_hw_hash: str) -> bytes:
    img = img.convert("RGB")
    pixels = _get_pixel_list(img)
    total_channels = len(pixels) * 3

    flat_channels = []
    for r, g, b in pixels:
        flat_channels.extend([r, g, b])

    indices = get_hw_chaos_indices(total_channels, passphrase, recipient_id, local_hw_hash)

    header_bits = "".join(str(flat_channels[indices[i]] & 1) for i in range(800))
    header_bytes = bytes(int(header_bits[i:i + 8], 2) for i in range(0, 800, 8))
    c3_len = int.from_bytes(header_bytes[64:68], "big")

    total_bytes = 100 + c3_len
    total_bits = total_bytes * 8

    if c3_len <= 0 or total_bits > total_channels:
        raise ValueError("This motherboard is not authorized to read this image, wrong passphrase, or image destroyed!")

    all_bits = "".join(str(flat_channels[indices[i]] & 1) for i in range(total_bits))
    return bytes(int(all_bits[i:i + 8], 2) for i in range(0, total_bits, 8))


def sync_telegram_users(cfg: dict):
    token = cfg.get("bot_token")
    if not token:
        console.print("[red]Please configure the Telegram Bot Token first.[/red]")
        return

    try:
        with console.status("[cyan]Syncing bot users...[/cyan]"):
            last_offset = cfg.get("last_update_offset", 0)
            params = {"timeout": 5}
            if last_offset:
                params["offset"] = last_offset
            resp = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", params=params, timeout=12).json()
        if not resp.get("ok"):
            console.print(f"[red]Telegram Error: {resp.get('description')}[/red]")
            return

        contacts = cfg.setdefault("contacts", {})
        found = 0
        for item in resp.get("result", []):
            msg = item.get("message") or item.get("channel_post") or {}
            chat = msg.get("chat")
            if chat and chat.get("id"):
                cid = str(chat["id"])
                name = chat.get("first_name") or chat.get("title") or "Anonymous"
                username = f"@{chat['username']}" if chat.get("username") else "Hidden"
                if cid not in contacts:
                    contacts[cid] = {"name": name, "username": username, "hw_hash": ""}
                    found += 1
                else:
                    contacts[cid]["name"] = name
                    contacts[cid]["username"] = username

        save_json_file(CONFIG_PATH, cfg)
        console.print(f"[bold green]✔ Sync complete (+{found} new | Total: {len(contacts)}).[/bold green]")
    except Exception as e:
        console.print(f"[red]Connection Error: {e}[/red]")


def select_recipient_with_hw(cfg: dict, local_hw_hash: str) -> tuple[str, str]:
    sync_telegram_users(cfg)
    contacts = cfg.get("contacts", {})

    menu_opts = []
    for cid, info in contacts.items():
        hw_status = f"HW: {info['hw_hash'][:14]}..." if info.get("hw_hash") else "HW: Not Set"
        menu_opts.append((cid, f"👤 {info['name']} ({cid})", hw_status))
    menu_opts.append(("MANUAL", "➕ Add New Recipient Manually", "Enter Chat ID"))

    target_cid = interactive_arrow_menu(
        title="SELECT RECIPIENT & MOTHERBOARD LOCK",
        subtitle="Choose target recipient using Up/Down arrow keys",
        options=menu_opts,
        footer_hint="Use [↑/↓] Arrow Keys • [Enter] to select recipient"
    )

    console.clear()
    if target_cid == "MANUAL":
        target_cid = Prompt.ask("Enter recipient Chat ID").strip()
        alias = Prompt.ask("Recipient alias", default="Ghost_Node")
        contacts[target_cid] = {"name": alias, "username": "Manual", "hw_hash": ""}

    saved_hw = contacts[target_cid].get("hw_hash", "")
    if saved_hw:
        console.print(f"[cyan]Registered motherboard fingerprint:[/cyan] [green]{saved_hw}[/green]")
        if not Confirm.ask("Use this motherboard fingerprint?", default=True):
            saved_hw = ""

    if not saved_hw:
        console.print("[dim]Type 'self' to test on your own machine, or enter the recipient's SHA-256 motherboard hash.[/dim]")
        hw_input = Prompt.ask("Enter recipient's motherboard fingerprint hash").strip()
        saved_hw = local_hw_hash if hw_input.lower() == "self" else hw_input.upper()
        contacts[target_cid]["hw_hash"] = saved_hw
        save_json_file(CONFIG_PATH, cfg)

    return target_cid, saved_hw


def sender_flow(cfg: dict, local_hw_hash: str):
    console.clear()
    console.print("[bold cyan]=== GH0STMSG SENDER PROTOCOL (Inline Blocks + Anti-Camera + HW Lock) ===[/bold cyan]\n")

    inline_blocks, msg = compose_inline_sequence()
    if not inline_blocks:
        console.print("[yellow]Message composition cancelled or empty.[/yellow]")
        Prompt.ask("Press Enter")
        return

    lang = detect_message_lang(msg or "EN")
    morse_code = text_to_morse(msg or "OK", lang) or ".-"

    attached_img_bytes = b""
    attached_img_name = ""
    for blk in inline_blocks:
        if blk["type"] == "image":
            attached_img_bytes = blk["data"]
            attached_img_name = blk.get("name", "inline_image.webp")
            break

    console.clear()
    if not cfg.get("bot_token"):
        cfg["bot_token"] = Prompt.ask("Enter Telegram Bot Token").strip()
        save_json_file(CONFIG_PATH, cfg)

    target_chat_id, target_hw_hash = select_recipient_with_hw(cfg, local_hw_hash)
    target_name = cfg["contacts"][target_chat_id]["name"]

    console.clear()
    passphrase = Prompt.ask(
        f"[bold red]Enter shared encryption passphrase for '{target_name}'[/bold red]",
        password=True
    )

    try:
        now_ts = get_strict_online_utc_timestamp()
    except Exception as e:
        console.print(f"[bold red]✖ {e}[/bold red]")
        Prompt.ask("Press Enter")
        return

    with console.status(f"[cyan]Locking {lang} message & inline blocks to target motherboard (24h/10h burn)...[/cyan]"):
        gh0st_blob = gh0st_hw_encrypt(
            msg, morse_code, passphrase, target_chat_id, target_hw_hash, now_ts, lang,
            attached_img_bytes=attached_img_bytes,
            attached_img_name=attached_img_name,
            inline_blocks=inline_blocks
        )

    needed_pixels = (len(gh0st_blob) * 8) // 3 + 5000
    c_w, c_h = 960, 640
    while c_w * c_h < needed_pixels:
        c_w = int(c_w * 1.25)
        c_h = int(c_h * 1.25)

    while True:
        art = generate_anti_camera_art(width=c_w, height=c_h)
        console.print(Panel(render_ascii_preview(art), title="Anti-Camera Moire Shield Canvas", expand=False, border_style="magenta"))
        canvas_choice = interactive_arrow_menu(
            title="CANVAS APPROVAL",
            subtitle=f"Canvas: {c_w}x{c_h} | Payload: {len(gh0st_blob)/1024:.1f} KB",
            options=[
                ("approve", "✅ Approve & Inject Encrypted Payload", "Proceed to delivery"),
                ("regen", "🔄 Regenerate New Optical Art", "Generate another Moire pattern"),
            ],
            footer_hint="Use [↑/↓] Arrow Keys • [Enter] to confirm"
        )
        if canvas_choice == "approve":
            break

    console.clear()
    stego_img = embed_hw_lsb(art, gh0st_blob, passphrase, target_chat_id, target_hw_hash)

    action = interactive_arrow_menu(
        title="DELIVERY METHOD",
        subtitle=f"Target: {target_name} ({target_chat_id}) | Language: {lang}" + (f" | Attachment: {attached_img_name}" if attached_img_name else ""),
        options=[
            ("telegram", "🚀 Send Directly via Telegram Bot", "Lossless document transmission"),
            ("file", "💾 Save Locally as PNG File", "Export to current directory"),
            ("both", "📦 Both (Telegram + Local File)", "Send via bot and save backup"),
        ],
        footer_hint="Use [↑/↓] Arrow Keys • [Enter] to dispatch"
    )
    console.clear()

    if action in ("file", "both"):
        out_path = Prompt.ask("Output filename", default=f"gh0st_{secrets.token_hex(4)}.png")
        stego_img.save(out_path, format="PNG")
        console.print(f"[bold green]✔ File saved: {out_path}[/bold green]")

    if action in ("telegram", "both"):
        try:
            with console.status(f"[cyan]Sending directly to '{target_name}'...[/cyan]"):
                buf = io.BytesIO()
                stego_img.save(buf, format="PNG")
                buf.seek(0)
                resp = requests.post(
                    f"https://api.telegram.org/bot{cfg['bot_token']}/sendDocument",
                    data={"chat_id": target_chat_id},
                    files={"document": (f"canvas_{secrets.token_hex(3)}.png", buf, "image/png")},
                    timeout=30
                ).json()

            if resp.get("ok"):
                result_msg = resp.get("result", {})
                sent_msg_id = result_msg.get("message_id")
                sent_doc = result_msg.get("document", {})
                sent_file_id = sent_doc.get("file_id")

                if sent_file_id:
                    inbox = cfg.setdefault("bot_sent_inbox", {})
                    chat_queue = inbox.setdefault(str(target_chat_id), [])
                    chat_queue.append({
                        "file_id": sent_file_id,
                        "message_id": sent_msg_id,
                        "ts": now_ts
                    })
                    if len(chat_queue) > 50:
                        inbox[str(target_chat_id)] = chat_queue[-50:]
                    save_json_file(CONFIG_PATH, cfg)

                console.print(f"[bold green]✔ Anti-camera image successfully sent to '{target_name}' (Msg ID: {sent_msg_id}).[/bold green]")
            else:
                console.print(f"[bold red]✖ Telegram Error: {resp.get('description')}[/bold red]")
        except Exception as e:
            console.print(f"[bold red]✖ Network Error: {e}[/bold red]")

    del msg, morse_code, passphrase, gh0st_blob, attached_img_bytes
    Prompt.ask("\nPress Enter")


def receiver_flow(cfg: dict, local_hw_hash: str):
    source = interactive_arrow_menu(
        title="GH0STMSG RECEIVER — SELECT SOURCE",
        subtitle="Choose where to load the encrypted anti-camera image from",
        options=[
            ("telegram", "📡 Fetch Latest Message from Telegram Bot", "Auto-downloads newest unread PNG"),
            ("file", "📂 Load Local PNG File from Disk", "Browse directories with arrow keys"),
            ("back", "↩️  Back to Main Menu", ""),
        ],
        footer_hint="Use [↑/↓] Arrow Keys • [Enter] to select"
    )
    if source == "back":
        return

    console.clear()
    console.print("[bold green]=== GH0STMSG RECEIVER (HW Lock + Self-Destruct + Anti-Camera Viewer) ===[/bold green]\n")

    known_cids = list(cfg.get("contacts", {}).keys())
    default_cid = known_cids[0] if len(known_cids) == 1 else None
    my_chat_id = Prompt.ask("[bold cyan]Enter your own Telegram Chat ID[/bold cyan]", default=default_cid).strip()
    passphrase = Prompt.ask("[bold red]Enter shared encryption passphrase[/bold red]", password=True)

    burn_ledger = load_json_file(BURN_LEDGER_PATH, {})
    local_file_path = None
    remote_read_times = {}
    tg_msg_id = None
    newest_update_id = None

    try:
        now_ts = get_strict_online_utc_timestamp()

        if source == "file":
            local_file_path = interactive_file_browser(os.getcwd(), (".png",))
            if not local_file_path:
                console.print("[yellow]File selection cancelled.[/yellow]")
                Prompt.ask("Press Enter")
                return
            console.print(f"[cyan]Selected file:[/cyan] [bold white]{local_file_path}[/bold white]")
            img = Image.open(local_file_path)
        else:
            token = cfg.get("bot_token")
            if not token:
                token = Prompt.ask("Enter Telegram Bot Token").strip()
                cfg["bot_token"] = token
                save_json_file(CONFIG_PATH, cfg)

            with console.status("[cyan]Fetching latest image from Telegram servers...[/cyan]"):
                last_offset = cfg.get("last_update_offset", 0)
                params = {"timeout": 5}
                if last_offset:
                    params["offset"] = last_offset

                updates = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", params=params, timeout=15).json()
                if not updates.get("ok"):
                    raise ConnectionError(f"Telegram API Error: {updates.get('description')}")

                results = updates.get("result", [])
                processed_msg_ids = set(cfg.get("processed_tg_msg_ids", []))
                file_id = None

                for item in results:
                    msg_obj = item.get("message") or item.get("channel_post") or {}
                    txt = msg_obj.get("text", "")
                    if "(TS:" in txt and ")" in txt:
                        try:
                            ts_part = txt.split("(TS:", 1)[1].split(")", 1)[0]
                            ts_pieces = ts_part.split(":")
                            uuid_line = next((ln for ln in txt.splitlines() if ln.startswith("ID:")), "")
                            uid_prefix = uuid_line.replace("ID:", "").replace("...", "").strip()
                            if uid_prefix and len(ts_pieces) >= 1:
                                remote_read_times[uid_prefix] = int(ts_pieces[0])
                        except Exception:
                            pass
                    elif txt.startswith("BURN_ACK:"):
                        parts = txt.split(":")
                        if len(parts) == 3:
                            remote_read_times[parts[1]] = int(parts[2])

                for item in reversed(results):
                    msg_obj = item.get("message") or item.get("channel_post") or {}
                    doc = msg_obj.get("document")
                    mid = msg_obj.get("message_id")
                    if doc and doc.get("mime_type") == "image/png" and mid not in processed_msg_ids:
                        file_id = doc["file_id"]
                        tg_msg_id = mid
                        newest_update_id = item.get("update_id")
                        break

                if not file_id:
                    chat_queue = cfg.get("bot_sent_inbox", {}).get(str(my_chat_id), [])
                    for entry in reversed(chat_queue):
                        mid = entry.get("message_id")
                        if mid not in processed_msg_ids and entry.get("file_id"):
                            file_id = entry["file_id"]
                            tg_msg_id = mid
                            break

                if not file_id:
                    raise ValueError("No new unread PNG file found for this Chat ID. Send a new message first.")

                file_info = requests.get(f"https://api.telegram.org/bot{token}/getFile?file_id={file_id}", timeout=15).json()
                dl_url = f"https://api.telegram.org/file/bot{token}/{file_info['result']['file_path']}"
                img = Image.open(io.BytesIO(requests.get(dl_url, timeout=25).content))

        try:
            gh0st_blob = extract_hw_lsb(img, passphrase, my_chat_id, local_hw_hash)
            morse_code, status_info = gh0st_hw_decrypt_with_ttl(
                gh0st_blob, passphrase, my_chat_id, local_hw_hash, now_ts, burn_ledger, remote_read_times
            )
            decoded_text = status_info.get("exact_text") or morse_to_text(morse_code, status_info.get("lang", "EN"))
        except PermissionError as burn_err:
            corrupted = destroy_image_permanently(
                img.size, local_file_path, cfg.get("bot_token"), my_chat_id, tg_msg_id
            )
            if tg_msg_id is not None:
                processed = cfg.setdefault("processed_tg_msg_ids", [])
                if tg_msg_id not in processed:
                    processed.append(tg_msg_id)
            if newest_update_id is not None:
                cfg["last_update_offset"] = newest_update_id + 1
            save_json_file(CONFIG_PATH, cfg)

            console.print(Panel(render_ascii_preview(corrupted), title="Destroyed Image (Corrupted Noise)", expand=False, border_style="red"))
            console.print(f"[bold red]{burn_err}[/bold red]")
            Prompt.ask("\nPress Enter")
            return

        if status_info["is_first_open"]:
            token = cfg.get("bot_token")
            if not token:
                raise ConnectionError("Bot Token is required to register the 10-hour self-destruct receipt.")
            expire_ts = status_info["first_read_ts"] + TTL_AFTER_READ_SECONDS
            expire_utc_str = datetime.fromtimestamp(expire_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            ack_msg = (
                f"⏳ Message opened & armed.\n"
                f"ID: {status_info['msg_uuid'][:12]}...\n"
                f"Expires at: {expire_utc_str} (TS:{status_info['first_read_ts']}:{expire_ts})"
            )
            ack_resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data={"chat_id": my_chat_id, "text": ack_msg},
                timeout=10
            ).json()
            if not ack_resp.get("ok"):
                raise ConnectionError("Failed to register self-destruct receipt on Telegram; display aborted.")

        if tg_msg_id is not None:
            processed = cfg.setdefault("processed_tg_msg_ids", [])
            if tg_msg_id not in processed:
                processed.append(tg_msg_id)
            if len(processed) > 200:
                cfg["processed_tg_msg_ids"] = processed[-200:]
        if newest_update_id is not None:
            cfg["last_update_offset"] = newest_update_id + 1
        save_json_file(CONFIG_PATH, cfg)

        rem_str = format_remaining_time(status_info["remaining_sec"])
        console.print(f"[bold green]✔ Motherboard hardware verified | Time remaining until destruction: {rem_str}[/bold green]")
        time.sleep(0.8)

        display_anti_camera_message(
            decoded_text,
            morse_code,
            rem_str,
            attached_img_bytes=status_info.get("attached_img_bytes", b""),
            attached_img_name=status_info.get("attached_img_name", ""),
            inline_blocks=status_info.get("inline_blocks", [])
        )

        del passphrase, gh0st_blob, morse_code, decoded_text
    except Exception as e:
        console.print(f"[bold red]✖ Operation aborted: {e}[/bold red]")

    Prompt.ask("\nPress Enter")


def show_hardware_identity(local_hw_hash: str, hw_details: dict):
    console.clear()
    console.print("[bold yellow]=== Physical Motherboard Hardware Identity ===[/bold yellow]\n")
    tbl = Table(box=box.ROUNDED, border_style="yellow", show_header=False)
    tbl.add_row("[cyan]Motherboard Vendor:[/cyan]", hw_details["vendor"])
    tbl.add_row("[cyan]Motherboard Model:[/cyan]", hw_details["model"])
    tbl.add_row("[cyan]Motherboard Serial:[/cyan]", hw_details["serial"])
    tbl.add_row("[cyan]BIOS Product UUID:[/cyan]", hw_details["uuid"])
    tbl.add_row("[bold green]Final Hardware Fingerprint:[/bold green]", f"[bold white]{local_hw_hash}[/bold white]")
    console.print(tbl)
    Prompt.ask("\nPress Enter")


def main():
    if not sys.platform.startswith("linux"):
        sys.stderr.write("Error: Linux only.\n")
        sys.exit(1)

    try:
        local_hw_hash, hw_details = get_motherboard_fingerprint()
    except Exception as e:
        console.print(Panel(f"[bold red]Hardware Security Error:[/bold red]\n{e}", border_style="red"))
        sys.exit(1)

    cfg = load_json_file(CONFIG_PATH, {"bot_token": "", "contacts": {}})

    while True:
        t_stat = "[green]Bot Connected[/green]" if cfg.get("bot_token") else "[red]Bot Not Set[/red]"
        u_count = len(cfg.get("contacts", {}))

        choice = interactive_arrow_menu(
            title="GH0STMSG CUI  |  PHANTOM STEGO-CRYPTO TERMINAL",
            subtitle=f"Bare-Metal Verified: {local_hw_hash[:24]}...  |  Board: {hw_details['model']}",
            options=[
                ("1", "📤 Sender Protocol", "Inline Blocks + Bound Image + HW Lock"),
                ("2", "📥 Receiver Protocol", "Decrypt + Unified Optical Shield + Image Viewer"),
                ("3", "🖥️  Motherboard Hardware Identity", f"Model: {hw_details['model']}"),
                ("4", "🤖 Telegram Bot & Contacts Sync", f"{t_stat} • Users: {u_count}"),
                ("0", "🚪 Exit GH0STMSG", "Wipe session & quit"),
            ],
            footer_hint="Use [↑/↓] Arrow Keys to move • [Enter] to open • [0/q] to exit"
        )

        if choice == "1":
            sender_flow(cfg, local_hw_hash)
        elif choice == "2":
            receiver_flow(cfg, local_hw_hash)
        elif choice == "3":
            show_hardware_identity(local_hw_hash, hw_details)
        elif choice == "4":
            console.clear()
            token = Prompt.ask("Enter Bot Token", default=cfg.get("bot_token") or None)
            cfg["bot_token"] = token.strip()
            save_json_file(CONFIG_PATH, cfg)
            sync_telegram_users(cfg)
            Prompt.ask("\nPress Enter")
        elif choice == "0":
            console.clear()
            break


if __name__ == "__main__":
    main()
