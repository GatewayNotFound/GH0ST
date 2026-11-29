# GH0ST
<img width="1031" height="699" alt="Screenshot_2026-11-29_23-05-31" src="https://github.com/user-attachments/assets/7126a197-b936-4be0-9330-6a3b842e00e2" />

**GH0ST** is a Linux-native cryptographic and steganographic CUI messaging application for confidential multi-line text and image exchange. Built in Python and compatible with **Nuitka** closed-source binary compilation, it combines multi-layer encryption, hardware-bound key derivation, optical anti-camera display shields, and strict expiration/self-destruct controls.

---

## Core Capabilities & Architecture

### 1. Multi-Layer Cryptography & Steganography
- **Triple Authenticated & Stream Cipher Cascade:** Encrypts payloads using **ChaCha20-Poly1305**, **AES-256-GCM**, and **AES-CTR**, authenticated with **HMAC-SHA512** over keys derived via **PBKDF2-HMAC-SHA512** (300,000 iterations).
- **Homophonic Substitution & Diagonal Transposition:** Encodes Morse representations into homophonic symbol tables and applies diagonal matrix transposition prior to symmetric encryption.
- **Exact UTF-8 Block Compression:** Compresses exact UTF-8 text and ordered inline blocks with `zlib` so Persian and English multi-line messages and punctuation are restored accurately.
- **Chaos-LSB Pixel Embedding:** Permutes carrier image RGB channels using a deterministic hardware- and key-seeded shuffle and embeds payload bits into least significant bits.

### 2. Hardware Binding & Anti-VM Protection
- **Bare-Metal Enforcement:** Blocks execution inside virtualized environments by checking `systemd-detect-virt`, `/proc/cpuinfo` hypervisor flags, DMI/sysfs attributes (`/sys/class/dmi/id/`), and common VM vendor signatures.
- **Motherboard Fingerprint Lock:** Computes a SHA-256 hardware fingerprint from motherboard vendor, model, serial number, BIOS product UUID, and machine ID, binding encryption keys and chaos channel indices to the target recipient's hardware and Telegram Chat ID.

### 3. Optical Anti-Camera Shield
- **40-Second Moiré Interference Mask:** Renders multi-line text and inline images inside an oscillating optical lattice with shutter-modulated borders and a live countdown.
- **Flash-Word Rapid Shutter Mode:** Cycles individual words across noise stripes and shifting padding over 6 cycles to hinder smartphone camera capture.
- **Terminal Buffer Wipe:** Clears the terminal display after viewing completes.

### 4. Inline Multi-Block Composer & Image Attachment
- **Inline Image Insertion Between Lines:** Allows composing multi-line Persian or English text and inserting compressed images anywhere between lines via `/img` (or `/image` / `/pic`), continuing text on subsequent lines, and finishing with `/end` or `Ctrl+D`.
- **Dynamic Carrier Canvas Scaling:** Automatically generates optical carrier artwork and scales canvas dimensions when inline images increase payload size.

### 5. Self-Destruct Timers & Secure Shredding
- **Online UTC Verification:** Fetches UTC timestamps from online headers to prevent local clock tampering.
- **24-Hour & 10-Hour Expiration Rules:** Enforces a **24-hour** expiration window if unread and a **10-hour** lifespan after first opening, recording state locally (`~/.gh0stmsg_burn_ledger.json`) and via Telegram expiration notices.
- **Disk Overwrite & Telegram Deletion:** Overwrites expired local files across multiple random passes (`Secure Shredding`) and calls Telegram's `deleteMessage` API when applicable.

### 6. Interactive Arrow-Driven CUI & File Browser
- **Keyboard Arrow Navigation:** Uses `↑` / `↓` (or `k` / `j`), `Enter`, and `q` / `ESC` across menus, canvas approvals, and delivery choices.
- **Interactive Directory & File Browser:** Navigate directories with `↑` / `↓` / `←` / `→` / `Enter` / `Backspace` and `~` to pick PNG or supported image files.

---

## Supported Operating Systems & Releases

GH0STMSG is designed for **Linux** systems exposing hardware identifiers via `sysfs`/DMI:

| Operating System / Distribution | Releases & Environment Notes | Support Status |
| :--- | :--- | :--- |
| **Pop!_OS** | Ubuntu-based Linux (`apt` package management and PEP 668 `externally-managed-environment` support) | Supported |
| **Debian** | Minimal headless and desktop Debian releases | Supported |
| **Ubuntu** | LTS and standard desktop/server releases | Supported |
| **Arch Linux & Derivatives** | Rolling distributions with Python 3 and required packages | Supported |
| **Fedora / RHEL Family** | RPM-based Linux distributions with `systemd-detect-virt` and `/sys/class/dmi/id` | Supported |

> Virtual machines (VMware, VirtualBox, QEMU/KVM, Xen, Hyper-V, Parallels, Bochs) are blocked by design on bare-metal checks.

---

## Installation & Setup

### Install System Packages (Debian / Ubuntu / Pop!_OS)

```bash
sudo apt update
sudo apt install -y python3-cryptography python3-pil python3-requests python3-rich
```

### Optional Virtual Environment Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Run from Source

Run with `sudo` on a physical Linux machine so `/sys/class/dmi/id/` attributes can be read:

```bash
chmod +x gh0stmsg.py
sudo python3 gh0stmsg.py
```

### Optional Closed-Source Build with Nuitka

```bash
python3 -m nuitka --onefile --follow-imports gh0stmsg.py
```

---

## Step-by-Step Usage Guide

1. **Retrieve Motherboard Fingerprint:** Run `sudo python3 gh0stmsg.py`, select **Motherboard Hardware Identity**, and share the 64-character SHA-256 fingerprint along with your Telegram Chat ID (or enter `self` for local testing).
2. **Configure Telegram Bot & Contacts:** Open **Telegram Bot & Contacts Sync**, enter your Telegram Bot Token, sync interacting users, or add a recipient manually with Chat ID and motherboard fingerprint.
3. **Compose & Send (`Sender Protocol`):**
   - Enter multi-line text (Persian or English).
   - Type `/img` on a new line to pick an image via the file browser, then continue typing lines.
   - Type `/end` (or press `Ctrl+D`) to finish, enter the shared passphrase, approve or regenerate the Moiré canvas, and choose **Telegram**, **File**, or **Both**.
4. **Receive & View (`Receiver Protocol`):**
   - Select **Telegram** (newest unread PNG) or **File** (interactive file browser), enter your Chat ID and passphrase, and choose **40s Moiré Interference Mask** or **Flash-Word** to view the message and inline images.

---

## Local State Files & Operational Notes

- `~/.gh0stmsg.json` stores bot configuration, contacts, and message-tracking state with `0600` permissions.
- `~/.gh0stmsg_burn_ledger.json` stores message read timestamps and expiration status with `0600` permissions.
- Local file shredding and Telegram message removal run when opening a message after its expiration window has elapsed.

---

## Repository Structure

```text
.
├── gh0stmsg.py        # Main CUI application (crypto, steganography, optical shield, file browser)
├── requirements.txt   # Python package dependencies
├── LICENSE            # MIT License
└── README.md          # Project documentation
```

---

## License

This project is licensed under the **MIT License**. See the `LICENSE` file for full terms.
