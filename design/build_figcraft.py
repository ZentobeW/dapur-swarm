"""Generate native FigCraft design file (`design/dapur-swarm.figcraft`) via figcraft-cli.

Creates 4 artboards matching DESIGN.md (Jakarta Kitchen Dispatch, ENERGY 3 / RHYTHM 3 / MOTION 2):
  1. Brand Tokens & Ticket System (1440 x 980)
  2. Step 1: Kondisi Dapur & Catatan Shift (1440 x 980)
  3. Step 3: Kendali Manajer / HITL Scoreboard (1440 x 980)
  4. Poster Instagram 4:5 Tech League 2026 (1080 x 1350)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN_DIR = ROOT / "design"
FIGCRAFT_CLI = Path(r"C:\Program Files\ArtCraft\FigCraft\figcraft-cli.exe")

# Verified WCAG AA Palette (DESIGN.md)
CREAM = "#F5EFE4"
PAPER = "#FFFDF9"
INK = "#181411"
CHARCOAL = "#4A423B"
MUTED_DARK = "#D6CCC0"
EMERALD = "#0D5C46"
EMERALD_SOFT = "#E3F2EC"
PANDAN_BRIGHT = "#7EE0B8"
SAMBAL = "#D9381E"
SAMBAL_SOFT = "#FDECE8"
SAMBAL_DEEP = "#9E2410"
CORAL_BRIGHT = "#FF9E85"
BORDER_SOFT = "#D8CFC0"


def text_node(
    name: str,
    chars: str,
    x: float,
    y: float,
    size: int = 16,
    weight: int = 400,
    color: str = INK,
    family: str = "DM Sans",
    width: float | None = None,
    align: str = "left",
    line_height: int | None = None,
) -> dict:
    props = {
        "fontFamily": family,
        "fontWeight": weight,
        "fontSize": size,
        "fill": color,
        "textAlign": align,
    }
    if line_height:
        props["lineHeight"] = line_height
    node = {
        "type": "text",
        "name": name,
        "x": x,
        "y": y,
        "text": chars,
        "props": props,
    }
    if width is not None:
        node["width"] = width
        props["textAutoResize"] = "height"
    return node


def rect_node(
    name: str,
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str = PAPER,
    stroke: str | None = None,
    stroke_weight: float = 1.5,
    radius: int = 10,
) -> dict:
    props: dict = {"fill": fill, "cornerRadius": radius}
    if stroke:
        props["stroke"] = stroke
        props["strokeWeight"] = stroke_weight
    return {
        "type": "rectangle",
        "name": name,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "props": props,
    }


def ticket_card(
    name: str,
    x: float,
    y: float,
    w: float,
    h: float,
    children: list[dict],
    fill: str = PAPER,
    focal: bool = False,
    radius: int = 12,
) -> list[dict]:
    """Ticket card with optional 4px solid ink offset shadow for the single focal card."""
    nodes = []
    if focal:
        nodes.append(
            rect_node(f"{name} Shadow", x + 5, y + 5, w, h, fill=INK, radius=radius)
        )
    frame = {
        "type": "frame",
        "name": name,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "props": {
            "fill": fill,
            "stroke": INK if focal else BORDER_SOFT,
            "strokeWeight": 2 if focal else 1.5,
            "cornerRadius": radius,
            "clip": True,
        },
        "children": children,
    }
    nodes.append(frame)
    return nodes


def stamp_badge(
    name: str,
    label: str,
    x: float,
    y: float,
    w: float,
    bg: str,
    fg: str,
    border: str,
) -> dict:
    return {
        "type": "frame",
        "name": name,
        "x": x,
        "y": y,
        "width": w,
        "height": 30,
        "props": {
            "fill": bg,
            "stroke": border,
            "strokeWeight": 1.5,
            "cornerRadius": 6,
        },
        "children": [
            text_node(
                f"{name} Text",
                label,
                10,
                7,
                size=12,
                weight=700,
                color=fg,
                family="IBM Plex Mono",
                width=w - 20,
                align="center",
            )
        ],
    }


def build_artboard_1_tokens() -> dict:
    swatches = [
        ("Warm Butter Cream", CREAM, INK, "Ground · 16.0:1"),
        ("Crisp Ticket Paper", PAPER, INK, "Surface · 18.0:1"),
        ("Cast-Iron Dark", INK, PAPER, "Core 2 · 18.0:1"),
        ("Pandan Emerald", EMERALD, PAPER, "Core 1 · 7.8:1"),
        ("Sambal Vermilion", SAMBAL, PAPER, "Accent · 4.6:1"),
    ]
    swatch_nodes = []
    for i, (title, bg, fg, ratio) in enumerate(swatches):
        sx = 64 + i * 264
        swatch_nodes.extend(
            ticket_card(
                f"Swatch {title}",
                sx,
                220,
                244,
                168,
                [
                    rect_node("Color Block", 12, 12, 220, 92, fill=bg, stroke=INK, stroke_weight=1, radius=8),
                    text_node("Hex", bg, 24, 46, size=18, weight=700, color=fg, family="IBM Plex Mono"),
                    text_node("Name", title, 16, 114, size=15, weight=700, color=INK),
                    text_node("Ratio", ratio, 16, 138, size=12, weight=500, color=CHARCOAL, family="IBM Plex Mono"),
                ],
                focal=(title == "Sambal Vermilion"),
            )
        )

    children = [
        rect_node("Dark Header", 0, 0, 1440, 164, fill=INK, radius=0),
        text_node("Eyebrow", "DAPUR-SWARM · DESIGN SYSTEM (ANTI-AI-SLOP)", 64, 34, size=13, weight=600, color=PANDAN_BRIGHT, family="IBM Plex Mono"),
        text_node("Title", "Jakarta Kitchen Dispatch: Ticket & Fire", 64, 62, size=40, weight=700, color=PAPER, family="Fraunces"),
        text_node("Dials", "DIAL: ENERGY 3  |  RHYTHM 3  |  MOTION 2  |  WCAG AA VERIFIED", 64, 118, size=13, weight=500, color=MUTED_DARK, family="IBM Plex Mono"),
        text_node("Section Palette", "01. Verified Palette (2 Core + 1 Deliberate Accent)", 64, 188, size=18, weight=700, color=INK),
        *swatch_nodes,
        text_node("Section Type", "02. Typography & Kitchen Ticket Motif", 64, 430, size=18, weight=700, color=INK),
        *ticket_card(
            "Typography Card",
            64,
            468,
            640,
            440,
            [
                text_node("Display Label", "DISPLAY / EDITORIAL HEADLINES · FRAUNCES", 28, 26, size=12, weight=600, color=EMERALD, family="IBM Plex Mono"),
                text_node("Display Sample", "Hemat Rp 40,9 Juta/Bulan", 28, 52, size=38, weight=700, color=INK, family="Fraunces"),
                text_node("Body Label", "UI COPY & TABLES · DM SANS", 28, 128, size=12, weight=600, color=EMERALD, family="IBM Plex Mono"),
                text_node(
                    "Body Sample",
                    "Tiga asisten AI bernegosiasi membagi stok ayam sebelum jam makan malam, lalu berhenti agar Manajer Operasional memegang kendali akhir.",
                    28,
                    154,
                    size=17,
                    weight=400,
                    color=CHARCOAL,
                    width=580,
                    line_height=27,
                ),
                text_node("Mono Label", "RUPIAH, KG & LP TIMING · IBM PLEX MONO (TABULAR)", 28, 266, size=12, weight=600, color=EMERALD, family="IBM Plex Mono"),
                text_node("Mono Sample", "Rp 2.391.188   |   0.6 kg basi   |   1.85 ms HiGHS LP", 28, 294, size=20, weight=600, color=INK, family="IBM Plex Mono"),
                stamp_badge("Stamp 1", "HARUS HABIS <16J", 28, 360, 170, SAMBAL_SOFT, SAMBAL_DEEP, SAMBAL),
                stamp_badge("Stamp 2", "SEPAKAT 3 BABAK", 214, 360, 170, EMERALD_SOFT, EMERALD, EMERALD),
                stamp_badge("Stamp 3", "TERKUNCI FIFO", 400, 360, 150, INK, PANDAN_BRIGHT, INK),
            ],
            focal=True,
        ),
        *ticket_card(
            "Motif Rules Card",
            736,
            468,
            640,
            440,
            [
                text_node("Motif Title", "Aturan Anti-AI-Slop Dapur-Swarm", 28, 28, size=24, weight=700, color=INK, family="Fraunces"),
                text_node(
                    "Motif Rules",
                    "1. Nol gradien biru-ungu, nol glassmorphism, nol ikon robot/sparkle.\n\n"
                    "2. Bayangan keras 5px solid ink hanya dipakai pada 1 kartu fokus utama per layar (meniru bon pesanan dapur).\n\n"
                    "3. Aksen Sambal Vermilion (#D9381E) dibatasi hanya untuk tombol aksi utama, peringatan stok kritis <16 jam, dan penanda langkah aktif.\n\n"
                    "4. Tombol Ringkas (Umum) vs Detail Teknis (Dev) memisahkan tampilan bisnis dari payload JSON & shadow price LP.",
                    28,
                    78,
                    size=15,
                    weight=400,
                    color=CHARCOAL,
                    width=584,
                    line_height=24,
                ),
            ],
            focal=False,
        ),
    ]
    return {
        "type": "frame",
        "name": "01: Brand Tokens & Kitchen Dispatch",
        "x": 0,
        "y": 0,
        "width": 1440,
        "height": 980,
        "props": {"fill": CREAM, "clip": True},
        "children": children,
    }


def build_artboard_2_step1() -> dict:
    children = [
        # Topbar
        rect_node("Topbar", 0, 0, 1440, 74, fill=PAPER, stroke=INK, stroke_weight=1.5, radius=0),
        rect_node("Logo Mark", 48, 18, 38, 38, fill=INK, radius=6),
        text_node("Logo Text", "DS", 56, 27, size=15, weight=700, color=PANDAN_BRIGHT, family="IBM Plex Mono"),
        text_node("App Title", "DAPUR-SWARM", 98, 17, size=16, weight=700, color=INK),
        text_node("Hub Sub", "Kemang Hub · 14:30 WIB", 98, 39, size=12, weight=500, color=CHARCOAL),
        rect_node("Mode Pill", 1060, 18, 232, 38, fill=CREAM, stroke=INK, stroke_weight=1.5, radius=8),
        rect_node("Mode Active", 1064, 22, 114, 30, fill=INK, radius=6),
        text_node("Mode Simple", "Umum", 1064, 29, size=13, weight=700, color=PAPER, width=114, align="center"),
        text_node("Mode Dev", "Teknis", 1180, 29, size=13, weight=600, color=CHARCOAL, width=108, align="center"),
        rect_node("Reset Btn", 1306, 18, 86, 38, fill=PAPER, stroke=INK, stroke_weight=1.5, radius=8),
        text_node("Reset Label", "Ulangi", 1306, 29, size=13, weight=700, color=INK, width=86, align="center"),

        # Dark Masthead Strip (ENERGY 3 focal hook)
        rect_node("Masthead", 48, 102, 1344, 152, fill=INK, radius=14),
        text_node("Step Tag", "LANGKAH 1 DARI 4 · PRA-SHIFT MAKAN MALAM", 80, 124, size=12, weight=600, color=PANDAN_BRIGHT, family="IBM Plex Mono"),
        text_node("Hero H1", "Cek Stok Kritis & Situasi Dapur", 80, 148, size=36, weight=700, color=PAPER, family="Fraunces"),
        text_node("Hero Sub", "Satu kulkas untuk 3 merek online. Cegah 14 kg ayam terbuang saat hujan deras Kemang.", 80, 200, size=15, weight=400, color=MUTED_DARK),
        rect_node("Baseline Box", 996, 124, 364, 108, fill="#25201B", stroke="#3E362E", stroke_weight=1, radius=10),
        text_node("Base Label", "RISIKO TEBAK MANUAL HARI INI", 1018, 140, size=11, weight=600, color=MUTED_DARK, family="IBM Plex Mono"),
        text_node("Base Profit", "Rp 825.200", 1018, 162, size=24, weight=700, color=PAPER, family="IBM Plex Mono"),
        text_node("Base Waste", "11,5 kg ayam basi", 1018, 196, size=14, weight=600, color=CORAL_BRIGHT, family="IBM Plex Mono"),

        # Left column: Stock Ticket + 3 Brands Ledger
        *ticket_card(
            "Chiller Ticket",
            48,
            282,
            660,
            296,
            [
                text_node("H2 Stock", "Stok Kulkas Sore Ini", 26, 22, size=20, weight=700, color=INK, family="Fraunces"),
                stamp_badge("Urgent Batch", "HARUS HABIS <16J", 456, 20, 178, SAMBAL_SOFT, SAMBAL_DEEP, SAMBAL),
                rect_node("Row 1", 26, 68, 608, 72, fill=SAMBAL_SOFT, stroke=SAMBAL, stroke_weight=1.5, radius=8),
                text_node("R1 Name", "Paha Ayam Fillet (Batch Kritis)", 42, 82, size=15, weight=700, color=INK),
                text_node("R1 Sub", "Kedaluwarsa dalam 16 jam · Prioritas keluar #1", 42, 106, size=13, weight=500, color=SAMBAL_DEEP),
                text_node("R1 Kg", "14 kg", 520, 88, size=22, weight=700, color=SAMBAL_DEEP, family="IBM Plex Mono", width=98, align="right"),
                rect_node("Row 2", 26, 152, 608, 56, fill=CREAM, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("R2 Name", "Paha Ayam Fillet (Batch Segar) · Tahan 48 jam", 42, 170, size=14, weight=600, color=INK),
                text_node("R2 Kg", "28 kg", 520, 168, size=18, weight=700, color=INK, family="IBM Plex Mono", width=98, align="right"),
                rect_node("Row 3", 26, 218, 608, 56, fill=CREAM, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("R3 Name", "Sambal Dasar Bawang & Cabai · Tahan 36 jam", 42, 236, size=14, weight=600, color=INK),
                text_node("R3 Kg", "28 kg", 520, 234, size=18, weight=700, color=INK, family="IBM Plex Mono", width=98, align="right"),
            ],
        ),
        *ticket_card(
            "Brands Ledger",
            48,
            602,
            660,
            326,
            [
                text_node("H2 Brands", "3 Merek Online + Paket Penyelamatan", 26, 22, size=20, weight=700, color=INK, family="Fraunces"),
                text_node("Brand Rows",
                    "Ayam Geprek Kilat   · ShopeeFood (28%)  · Untung Rp 4.200/porsi\n\n"
                    "RiceBowl Bento       · GrabFood (24%)     · Untung Rp 8.900/porsi\n\n"
                    "Dapur Direct            · Web/WA D2C (4%) · Untung Rp 14.500/porsi\n\n"
                    "Hujan Hemat 2-Pack · D2C Rescue (4%)   · Untung Rp 16.200/paket",
                    26, 74, size=15, weight=500, color=INK, width=608, line_height=26
                ),
            ],
        ),

        # Right column: Focal Shift Dispatch Form (tactile offset ink shadow!)
        *ticket_card(
            "Shift Dispatch Form",
            738,
            282,
            654,
            646,
            [
                text_node("Form Kicker", "CATATAN LAPANGAN -> BATASAN AI", 30, 26, size=12, weight=600, color=EMERALD, family="IBM Plex Mono"),
                text_node("Form H2", "Ada Situasi Apa Hari Ini?", 30, 50, size=26, weight=700, color=INK, family="Fraunces"),
                rect_node("Chip 1", 30, 102, 210, 38, fill=INK, radius=8),
                text_node("C1 Txt", "Hujan Deras + Fryer Error", 30, 112, size=13, weight=700, color=PAPER, width=210, align="center"),
                rect_node("Chip 2", 252, 102, 180, 38, fill=CREAM, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("C2 Txt", "Ramai Gajian (25)", 252, 112, size=13, weight=600, color=INK, width=180, align="center"),
                rect_node("Chip 3", 444, 102, 178, 38, fill=CREAM, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("C3 Txt", "Badai + Fryer Mati", 444, 112, size=13, weight=600, color=INK, width=178, align="center"),
                text_node("Weather Label", "Cuaca 18:00 WIB & Dampak Kurir", 30, 166, size=13, weight=700, color=INK),
                rect_node("Weather Field", 30, 192, 594, 48, fill=PAPER, stroke=INK, stroke_weight=1.5, radius=8),
                text_node("Weather Val", "Hujan Deras (18:00 WIB)   ·   Kurir Ojol Turun 25%", 46, 206, size=15, weight=500, color=INK),
                text_node("Note Label", "Catatan Bebas Kepala Dapur", 30, 264, size=13, weight=700, color=INK),
                rect_node("Note Box", 30, 290, 594, 198, fill=PAPER, stroke=INK, stroke_weight=1.5, radius=8),
                text_node(
                    "Note Text",
                    "BMKG prediksi hujan deras jam 18.00 WIB, pickup kurir turun ~25%. Termostat fryer #2 eror jadi jangan paksa di atas 85 pesanan/jam. Batch ayam 14 kg wajib habis sebelum besok pagi! Jaga minimal 15% stok untuk Ayam Geprek Kilat.",
                    48,
                    310,
                    size=15,
                    weight=400,
                    color=CHARCOAL,
                    width=558,
                    line_height=25,
                ),
                rect_node("CTA Shadow", 34, 524, 594, 62, fill=INK, radius=10),
                rect_node("Primary CTA", 30, 520, 594, 62, fill=SAMBAL, stroke=INK, stroke_weight=2, radius=10),
                text_node("CTA Label", "Mulai Rapat 3 Asisten AI (3 Putaran)", 30, 540, size=17, weight=700, color=PAPER, width=594, align="center"),
                text_node("CTA Hint", "AI berhenti sebelum mengubah POS agar manajer menyetujui angka akhir.", 30, 600, size=13, weight=500, color=CHARCOAL, width=594, align="center"),
            ],
            focal=True,
        ),
    ]
    return {
        "type": "frame",
        "name": "02: Step 1 Kondisi Dapur",
        "x": 1520,
        "y": 0,
        "width": 1440,
        "height": 980,
        "props": {"fill": CREAM, "clip": True},
        "children": children,
    }


def build_artboard_3_step3_hitl() -> dict:
    children = [
        # Dark Cast-Iron Live Scoreboard Banner (HERO FOCAL POINT)
        rect_node("Scoreboard", 48, 44, 1344, 214, fill=INK, radius=16),
        text_node("SB Kicker", "LANGKAH 3 · KENDALI MANAJER (HUMAN-IN-THE-LOOP AKTIF)", 80, 68, size=12, weight=600, color=PANDAN_BRIGHT, family="IBM Plex Mono"),
        text_node("SB Title", "Untung Malam Ini & Ayam Terselamatkan", 80, 92, size=30, weight=700, color=PAPER, family="Fraunces"),
        stamp_badge("LP Pill", "DIHITUNG PASTI · 1.9 ms", 1126, 68, 232, "#25201B", PANDAN_BRIGHT, PANDAN_BRIGHT),

        # 3 Scoreboard metrics inside dark band
        text_node("M1 Label", "PROYEKSI UNTUNG BERSIH", 80, 146, size=11, weight=600, color=MUTED_DARK, family="IBM Plex Mono"),
        text_node("M1 Val", "Rp 2.391.188", 80, 166, size=36, weight=700, color=PAPER, family="Fraunces"),
        text_node("M1 Sub", "+Rp 1.565.988 vs manual (~Rp 46,9 jt/bln)", 80, 214, size=13, weight=600, color=PANDAN_BRIGHT, family="IBM Plex Mono"),

        text_node("M2 Label", "AYAM TERBUANG (BASI)", 576, 146, size=11, weight=600, color=MUTED_DARK, family="IBM Plex Mono"),
        text_node("M2 Val", "0.6 kg", 576, 166, size=36, weight=700, color=PANDAN_BRIGHT, family="Fraunces"),
        text_node("M2 Sub", "Turun 94,8% dari 11,5 kg · 27,2 kg CO2e dicegah", 576, 214, size=13, weight=500, color=MUTED_DARK, family="IBM Plex Mono"),

        text_node("M3 Label", "BEBAN PENGGORENGAN", 1040, 146, size=11, weight=600, color=MUTED_DARK, family="IBM Plex Mono"),
        text_node("M3 Val", "79.5 / jam", 1040, 166, size=36, weight=700, color=PAPER, family="Fraunces"),
        text_node("M3 Sub", "Aman di bawah batas 80/jam (<12 mnt)", 1040, 214, size=13, weight=500, color=MUTED_DARK, family="IBM Plex Mono"),

        # Left: Sliders Control Desk (focal ticket)
        *ticket_card(
            "Manager Sliders Desk",
            48,
            286,
            560,
            644,
            [
                text_node("S Title", "Atur Sendiri Aturan Dapur", 28, 26, size=24, weight=700, color=INK, family="Fraunces"),
                text_node("S1 Lbl", "Jatah minimal Ayam Geprek Kilat", 28, 86, size=15, weight=700, color=INK),
                text_node("S1 Val", "25%", 468, 86, size=16, weight=700, color=EMERALD, family="IBM Plex Mono", width=64, align="right"),
                rect_node("S1 Track", 28, 118, 504, 10, fill=CREAM, radius=99),
                rect_node("S1 Fill", 28, 118, 252, 10, fill=EMERALD, radius=99),

                text_node("S2 Lbl", "Diskon paket Hujan Hemat 2-Pack (D2C)", 28, 168, size=15, weight=700, color=INK),
                text_node("S2 Val", "15%", 468, 168, size=16, weight=700, color=EMERALD, family="IBM Plex Mono", width=64, align="right"),
                rect_node("S2 Track", 28, 200, 504, 10, fill=CREAM, radius=99),
                rect_node("S2 Fill", 28, 200, 260, 10, fill=EMERALD, radius=99),

                text_node("S3 Lbl", "Batas maksimal goreng per jam", 28, 250, size=15, weight=700, color=INK),
                text_node("S3 Val", "80 / jam", 438, 250, size=16, weight=700, color=EMERALD, family="IBM Plex Mono", width=94, align="right"),
                rect_node("S3 Track", 28, 282, 504, 10, fill=CREAM, radius=99),
                rect_node("S3 Fill", 28, 282, 210, 10, fill=EMERALD, radius=99),

                text_node("S4 Lbl", "Cadangan selisih timbang kru dapur", 28, 332, size=15, weight=700, color=INK),
                text_node("S4 Val", "8%", 468, 332, size=16, weight=700, color=EMERALD, family="IBM Plex Mono", width=64, align="right"),
                rect_node("S4 Track", 28, 364, 504, 10, fill=CREAM, radius=99),
                rect_node("S4 Fill", 28, 364, 270, 10, fill=EMERALD, radius=99),

                rect_node("Commit Shadow", 32, 540, 504, 60, fill=INK, radius=10),
                rect_node("Commit CTA", 28, 536, 504, 60, fill=SAMBAL, stroke=INK, stroke_weight=2, radius=10),
                text_node("Commit Txt", "Setujui & Terapkan Rencana ke Dapur", 28, 555, size=16, weight=700, color=PAPER, width=504, align="center"),
            ],
            focal=True,
        ),

        # Right: Live Kitchen Allocation Ticket
        *ticket_card(
            "Kitchen Allocation Ticket",
            638,
            286,
            754,
            644,
            [
                text_node("A Title", "Bon Pembagian Menu Malam Ini", 28, 26, size=24, weight=700, color=INK, family="Fraunces"),
                text_node("A Sub", "Berubah otomatis dalam <3 ms setiap slider digeser.", 28, 60, size=14, weight=400, color=CHARCOAL),
                rect_node("Row H", 28, 102, 698, 42, fill=CREAM, radius=6),
                text_node("Col H", "MEREK & SALURAN                     PORSI        AYAM      TOTAL UNTUNG", 44, 114, size=12, weight=700, color=CHARCOAL, family="IBM Plex Mono"),

                rect_node("Alloc 1", 28, 154, 698, 66, fill=PAPER, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("A1", "Ayam Geprek Kilat (ShopeeFood 28%)      57 porsi     8.6 kg    Rp 239.400", 44, 176, size=14, weight=600, color=INK, family="IBM Plex Mono"),

                rect_node("Alloc 2", 28, 230, 698, 66, fill=PAPER, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("A2", "RiceBowl Bento (GrabFood 24%)           10 porsi     1.5 kg    Rp 89.000", 44, 252, size=14, weight=600, color=INK, family="IBM Plex Mono"),

                rect_node("Alloc 3", 28, 306, 698, 66, fill=PAPER, stroke=BORDER_SOFT, stroke_weight=1, radius=8),
                text_node("A3", "Dapur Direct (Web/WA D2C 4%)            73 porsi    11.7 kg    Rp 1.058.500", 44, 328, size=14, weight=600, color=INK, family="IBM Plex Mono"),

                rect_node("Alloc 4", 28, 382, 698, 72, fill=EMERALD_SOFT, stroke=EMERALD, stroke_weight=1.5, radius=8),
                text_node("A4", "Hujan Hemat 2-Pack (Rescue D2C 4%)      42 paket    12.6 kg    Rp 680.400", 44, 408, size=14, weight=700, color=EMERALD, family="IBM Plex Mono"),

                text_node("Comp H", "Perbandingan Langsung vs Cara Manual", 28, 492, size=17, weight=700, color=INK, family="Fraunces"),
                text_node("Comp B1", "Untung DAPUR-SWARM: Rp 2.039.700 (naik +Rp 1.214.500)", 28, 526, size=14, weight=600, color=EMERALD),
                rect_node("Bar 1", 28, 552, 698, 12, fill=EMERALD, radius=99),
                text_node("Comp B2", "Ayam terbuang turun 94,8% (dari 11,5 kg menjadi 0,6 kg)", 28, 580, size=14, weight=600, color=INK),
                rect_node("Bar 2 Bg", 28, 606, 698, 12, fill=SAMBAL_SOFT, radius=99),
                rect_node("Bar 2 Fg", 28, 606, 48, 12, fill=EMERALD, radius=99),
            ],
        ),
    ]
    return {
        "type": "frame",
        "name": "03: Step 3 Kendali Manajer (HITL)",
        "x": 3040,
        "y": 0,
        "width": 1440,
        "height": 980,
        "props": {"fill": CREAM, "clip": True},
        "children": children,
    }


def build_artboard_4_poster() -> dict:
    """1080 x 1350 (4:5) Tech League 2026 Instagram Poster Draft."""
    children = [
        rect_node("Top Dark", 0, 0, 1080, 560, fill=INK, radius=0),
        stamp_badge("Comp Tag", "TECH LEAGUE 2026 · IPB UNIVERSITY", 68, 56, 360, "#25201B", PANDAN_BRIGHT, PANDAN_BRIGHT),
        text_node("Poster Brand", "DAPUR-SWARM", 68, 118, size=66, weight=700, color=PAPER, family="Fraunces"),
        text_node(
            "Poster Hook",
            "Pangkas 94% Sampah Makanan & Naikkan Untung Cloud Kitchen +Rp 40,9 Juta/Bulan",
            68,
            210,
            size=34,
            weight=700,
            color=PANDAN_BRIGHT,
            family="Fraunces",
            width=944,
            line_height=46,
        ),
        text_node(
            "Poster Sub",
            "Tiga agen AI (Profit, Penjaga Bahan Basi, Kecepatan Dapur) bernegosiasi bersama solver matematika deterministik dan jeda kendali manusia sebelum mengubah stok POS.",
            68,
            390,
            size=20,
            weight=400,
            color=MUTED_DARK,
            width=944,
            line_height=32,
        ),
        *ticket_card(
            "Poster Impact Card",
            68,
            606,
            944,
            348,
            [
                text_node("P1", "MASALAH NYATA CLOUD KITCHEN INDONESIA", 36, 30, size=14, weight=700, color=SAMBAL_DEEP, family="IBM Plex Mono"),
                text_node(
                    "P2",
                    "Komisi aplikasi pesan-antar mencapai 20% hingga 30%. Saat hujan deras dan stok dibagi 3 merek virtual, ayam cepat basi terbuang hingga 11,5 kg per malam.",
                    36,
                    64,
                    size=21,
                    weight=500,
                    color=INK,
                    width=872,
                    line_height=34,
                ),
                rect_node("Stat 1", 36, 200, 420, 112, fill=EMERALD_SOFT, stroke=EMERALD, stroke_weight=1.5, radius=10),
                text_node("S1 Big", "+Rp 40,9 Juta", 58, 218, size=34, weight=700, color=EMERALD, family="Fraunces"),
                text_node("S1 Sub", "Tambahan untung bersih / bulan / dapur", 58, 268, size=15, weight=600, color=INK),
                rect_node("Stat 2", 488, 200, 420, 112, fill=SAMBAL_SOFT, stroke=SAMBAL, stroke_weight=1.5, radius=10),
                text_node("S2 Big", "0.6 kg Basi", 510, 218, size=34, weight=700, color=SAMBAL_DEEP, family="Fraunces"),
                text_node("S2 Sub", "Turun dari 11,5 kg · 27 kg CO2e dicegah", 510, 268, size=15, weight=600, color=INK),
            ],
            focal=True,
        ),
        *ticket_card(
            "QR Callout",
            68,
            996,
            944,
            286,
            [
                text_node("QR Title", "Coba Demo Live Tanpa Login", 36, 36, size=30, weight=700, color=INK, family="Fraunces"),
                text_node(
                    "QR Body",
                    "Geser sendiri slider kendali manajer, lihat 3 agen bernegosiasi real-time, dan unduh jadwal masak dapur (CSV).",
                    36,
                    88,
                    size=19,
                    weight=400,
                    color=CHARCOAL,
                    width=580,
                    line_height=30,
                ),
                stamp_badge("QR Tag", "SIMPAN QR LIVE URL DI KOTAK KANAN", 36, 212, 340, INK, PANDAN_BRIGHT, INK),
                rect_node("QR Box", 676, 34, 224, 218, fill=CREAM, stroke=INK, stroke_weight=2, radius=12),
                text_node("QR Placeholder", "[TEMPEL QR\nLIVE APP]", 676, 112, size=18, weight=700, color=INK, family="IBM Plex Mono", width=224, align="center"),
            ],
        ),
    ]
    return {
        "type": "frame",
        "name": "04: Poster Instagram 4:5 (1080x1350)",
        "x": 4560,
        "y": 0,
        "width": 1080,
        "height": 1350,
        "props": {"fill": CREAM, "clip": True},
        "children": children,
    }


def main() -> None:
    DESIGN_DIR.mkdir(parents=True, exist_ok=True)
    script = [
        {"command": "node.create", "params": build_artboard_1_tokens()},
        {"command": "node.create", "params": build_artboard_2_step1()},
        {"command": "node.create", "params": build_artboard_3_step3_hitl()},
        {"command": "node.create", "params": build_artboard_4_poster()},
    ]
    script_path = DESIGN_DIR / "dapur_swarm_figcraft_script.json"
    out_file = DESIGN_DIR / "dapur-swarm.figcraft"
    preview_png = DESIGN_DIR / "dapur-swarm-preview.png"

    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    cmd = [str(FIGCRAFT_CLI), "run", str(script_path), "--out", str(out_file)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print("FIGCRAFT RUN FAILED:", res.stderr, res.stdout)
        sys.exit(res.returncode)
    print("Generated:", out_file)

    render_cmd = [str(FIGCRAFT_CLI), "render", str(out_file), "--out", str(preview_png)]
    res2 = subprocess.run(render_cmd, capture_output=True, text=True)
    if res2.returncode == 0:
        print("Rendered preview:", preview_png)
    else:
        print("Render note:", res2.stderr)


if __name__ == "__main__":
    main()
