"""Generate native FigCraft file (`design/dapur-swarm-stitch.figcraft`) mirroring
the de-boxed Open Fresh Daylight Studio (Opsi A - Final) and Open Warm Culinary Atelier
(Opsi B - Alt) layouts with ZERO forced nested boxes.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN_DIR = ROOT / "design"
FIGCRAFT_CLI = Path(r"C:\Program Files\ArtCraft\FigCraft\figcraft-cli.exe")


def txt(
    name: str,
    chars: str,
    x: float,
    y: float,
    size: int = 14,
    weight: int = 400,
    color: str = "#0F172A",
    family: str = "DM Sans",
    width: float | None = None,
    align: str = "left",
    line_height: int | None = None,
) -> dict:
    props: dict = {
        "fontFamily": family,
        "fontWeight": weight,
        "fontSize": size,
        "fill": color,
        "textAlign": align,
    }
    if line_height:
        props["lineHeight"] = line_height
    node: dict = {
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


def rect(
    name: str,
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str = "#FFFFFF",
    stroke: str | None = None,
    stroke_weight: float = 1.0,
    radius: int = 0,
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


def pill(
    name: str,
    label: str,
    x: float,
    y: float,
    w: float,
    bg: str,
    fg: str,
    h: float = 24,
    radius: int = 999,
) -> dict:
    return {
        "type": "frame",
        "name": name,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "props": {"fill": bg, "cornerRadius": radius},
        "children": [
            txt(
                f"{name} Text",
                label,
                6,
                4,
                size=11,
                weight=600,
                color=fg,
                family="IBM Plex Mono",
                width=w - 12,
                align="center",
            )
        ],
    }


def build_open_screen(
    title: str,
    offset_x: float,
    white: str,
    mist: str,
    soft: str,
    hairline: str,
    ink: str,
    slate: str,
    primary: str,
    primary_soft: str,
    amber: str,
    amber_soft: str,
    amber_line: str,
    display_font: str,
) -> dict:
    # Layout coordinates (1440 x 900)
    # Topbar: y=0..60
    # Open Metrics Ribbon: y=60..158 (height 98, pure typography + vertical hairlines)
    # Split Canvas: y=158..900
    #   Left Pane (Pure White): x=0..896
    #   Right Pane (Single Soft Mist Surface): x=896..1440 (w=544)
    rx = 896
    rw = 544

    children = [
        # 1. TOPBAR (y=0..60) with primary emerald CTA naturally anchored
        rect("Topbar", 0, 0, 1440, 60, fill=white),
        rect("Topbar Hairline", 0, 59, 1440, 1, fill=hairline),
        rect("Brand Mark", 32, 14, 32, 32, fill=primary, radius=8),
        txt("Brand DS", "DS", 32, 22, size=12, weight=700, color="#FFFFFF", family="IBM Plex Mono", width=32, align="center"),
        txt("Brand Title", "DAPUR-SWARM", 74, 19, size=15, weight=700, color=ink, family=display_font),
        txt("Brand Sep", "/", 196, 19, size=15, weight=400, color=hairline),
        txt("Brand Sub", "Kemang Hub · 14:30 WIB", 210, 21, size=13, weight=400, color=slate),
        pill("Ready Pill", "Siap Dinner Rush", 374, 18, 124, primary_soft, primary),

        rect("Mode Toggle", 884, 13, 128, 34, fill=soft, radius=999),
        rect("Mode Active", 887, 16, 62, 28, fill=white, radius=999),
        txt("Mode Umum", "Umum", 887, 22, size=12, weight=600, color=primary, width=62, align="center"),
        txt("Mode Teknis", "Teknis", 949, 22, size=12, weight=500, color=slate, width=60, align="center"),

        txt("Btn Timbang", "Timbang 22:00", 1028, 22, size=12, weight=600, color=slate),
        txt("Btn Reset", "Reset", 1136, 22, size=12, weight=600, color=slate),
        rect("Primary CTA", 1192, 11, 216, 38, fill=primary, radius=8),
        txt("CTA Label", "Terapkan ke Toko & Dapur", 1192, 21, size=13, weight=600, color="#FFFFFF", width=216, align="center"),

        # 2. OPEN METRICS RIBBON (y=60..158, ZERO CARD BOXES)
        rect("Metrics Ribbon Bg", 0, 60, 1440, 98, fill=mist),
        rect("Metrics Hairline", 0, 157, 1440, 1, fill=hairline),

        # Metric 1: Untung Malam Ini
        txt("M1 Lbl", "Untung Malam Ini", 32, 76, size=12, weight=500, color=slate),
        txt("M1 Num", "Rp 2.039.700", 32, 98, size=24, weight=700, color=ink, family="IBM Plex Mono"),
        pill("M1 Lift", "+Rp 1.214.500 vs manual", 224, 100, 166, primary_soft, primary),
        txt("M1 Sub", "+Rp 36.435.000 / bulan per dapur", 32, 132, size=11, weight=400, color=slate, family="IBM Plex Mono"),

        # Vertical Hairline 1
        rect("VDiv 1", 436, 78, 1, 66, fill=hairline),

        # Metric 2: Ayam Basi Terbuang
        txt("M2 Lbl", "Ayam Basi Terbuang", 464, 76, size=12, weight=500, color=slate),
        txt("M2 Num", "0.6 kg", 464, 98, size=24, weight=700, color=primary, family="IBM Plex Mono"),
        pill("M2 Drop", "-94.8%", 568, 100, 62, primary_soft, primary),
        txt("M2 Sub", "27.25 kg CO2e dicegah malam ini", 464, 132, size=11, weight=400, color=slate, family="IBM Plex Mono"),

        # Vertical Hairline 2
        rect("VDiv 2", 772, 78, 1, 66, fill=hairline),

        # Metric 3: Beban Penggorengan
        txt("M3 Lbl", "Beban Penggorengan", 800, 76, size=12, weight=500, color=slate),
        txt("M3 Num", "79.5 / jam", 800, 98, size=24, weight=700, color=ink, family="IBM Plex Mono"),
        pill("M3 Load", "99.4%", 958, 100, 56, amber_soft, amber),
        rect("M3 Track", 800, 135, 130, 5, fill=hairline, radius=99),
        rect("M3 Fill", 800, 135, 128, 5, fill=amber, radius=99),
        txt("M3 Sub", "batas 80 / jam", 940, 130, size=11, weight=400, color=slate, family="IBM Plex Mono"),

        # Vertical Hairline 3
        rect("VDiv 3", 1126, 78, 1, 66, fill=hairline),

        # Metric 4: Status Hitung (Open metadata, zero forced box)
        txt("M4 Lbl", "Status Hitung", 1154, 76, size=12, weight=500, color=slate),
        txt("M4 Val", "LP Optimal · 1.2 ms", 1154, 101, size=14, weight=700, color=primary, family="IBM Plex Mono"),
        txt("M4 Link", "Coba edit demo", 1154, 128, size=12, weight=600, color=primary),

        # 3. OPEN 2-COLUMN SPLIT CANVAS
        # Right Pane Single Soft Surface
        rect("Right Soft Surface", rx, 158, rw, 742, fill=mist),
        rect("Split Vertical Hairline", rx, 158, 1, 742, fill=hairline),

        # ==================== LEFT WORKSPACE (PURE WHITE, HAIRLINE SEPARATED) ====================
        # Zone 1: Stok Chiller Kemang (Flat 3-item strip, no nested bordered cards)
        txt("Z1 Title", "Stok Chiller Kemang", 32, 182, size=15, weight=700, color=ink, family=display_font),
        txt("Z1 Meta", "Total 70 kg · Susut 8%", 690, 184, size=12, weight=500, color=slate, family="IBM Plex Mono", width=174, align="right"),

        rect("Ch1 Urgent", 32, 212, 266, 60, fill=amber_soft, radius=10),
        txt("Ch1 Name", "Ayam (Batch Kritis)", 46, 224, size=13, weight=700, color=ink),
        txt("Ch1 Kg", "14 kg", 232, 223, size=14, weight=700, color=amber, family="IBM Plex Mono", width=52, align="right"),
        txt("Ch1 FootL", "Prioritas 1", 46, 246, size=11, weight=600, color=amber),
        txt("Ch1 FootR", "tahan 16 jam", 184, 246, size=11, weight=500, color=amber, width=100, align="right"),

        rect("Ch2 Sambal", 314, 212, 266, 60, fill=mist, radius=10),
        txt("Ch2 Name", "Sambal Dasar", 328, 224, size=13, weight=700, color=ink),
        txt("Ch2 Kg", "28 kg", 514, 223, size=14, weight=700, color=ink, family="IBM Plex Mono", width=52, align="right"),
        txt("Ch2 FootL", "Bumbu", 328, 246, size=11, weight=500, color=slate),
        txt("Ch2 FootR", "tahan 36 jam", 466, 246, size=11, weight=400, color=slate, width=100, align="right"),

        rect("Ch3 Fresh", 596, 212, 268, 60, fill=mist, radius=10),
        txt("Ch3 Name", "Ayam (Batch Segar)", 610, 224, size=13, weight=700, color=ink),
        txt("Ch3 Kg", "28 kg", 798, 223, size=14, weight=700, color=ink, family="IBM Plex Mono", width=52, align="right"),
        txt("Ch3 FootL", "Stok Segar", 610, 246, size=11, weight=500, color=slate),
        txt("Ch3 FootR", "tahan 48 jam", 750, 246, size=11, weight=400, color=slate, width=100, align="right"),

        # Zone 1 -> Zone 2 Hairline
        rect("ZDiv 1", 32, 286, 832, 1, fill=hairline),

        # Zone 2: Situasi Shift & Rapat 3 AI (Refined Composer Input)
        txt("Z2 Title", "Situasi Shift & Rapat 3 AI", 32, 304, size=15, weight=700, color=ink, family=display_font),
        txt("Z2 Meta", "Hujan · Kurir -25%", 714, 306, size=12, weight=500, color=slate, family="IBM Plex Mono", width=150, align="right"),

        txt("Preset Cap", "Skenario cepat:", 32, 338, size=12, weight=500, color=slate),
        pill("Chip 1", "Hujan + Fryer Error", 132, 331, 142, ink, "#FFFFFF", h=28),
        rect("Chip 2 Bg", 282, 331, 102, 28, fill=white, stroke=hairline, radius=999),
        txt("Chip 2", "Ramai Gajian", 282, 338, size=12, weight=500, color=slate, width=102, align="center"),
        rect("Chip 3 Bg", 392, 331, 134, 28, fill=white, stroke=hairline, radius=999),
        txt("Chip 3", "Badai + Fryer Mati", 392, 338, size=12, weight=500, color=slate, width=134, align="center"),

        # Visible Input Label + Helper
        txt("Input Lbl", "Catatan Kepala Dapur", 32, 370, size=12, weight=600, color=ink),
        txt("Input Hint", "Tulis kendala alat, cuaca, atau stok kritis", 594, 371, size=11, weight=400, color=slate, width=270, align="right"),

        # Unified Soft-Tinted Input Composer with Integrated Footer Action Bar
        rect("Composer Bg", 32, 392, 832, 92, fill=mist, stroke="#D5DFDA", stroke_weight=1, radius=12),
        txt(
            "Note Text",
            "Fryer #2 melambat saat hujan. Habiskan 14 kg ayam kritis sebelum pukul 21:30 WIB agar tidak terbuang.",
            48, 405, size=13, weight=400, color=ink, width=800, line_height=20,
        ),
        rect("Composer Foot Line", 32, 438, 832, 1, fill=hairline),
        txt("Composer Note", "Dibaca otomatis oleh 3 asisten AI", 48, 454, size=11, weight=400, color=slate),
        rect("Btn Run AI", 648, 445, 204, 32, fill=primary_soft, radius=8),
        txt("Lbl Run AI", "Jalankan Rapat 3 Asisten AI", 648, 454, size=12, weight=600, color=primary, width=204, align="center"),

        # Zone 2 -> Zone 3 Hairline
        rect("ZDiv 2", 32, 500, 832, 1, fill=hairline),

        # Zone 3: Alokasi Porsi 4 Brand Virtual (Open Hairline List - Zero Floating Cards!)
        txt("Z3 Title", "Alokasi Porsi 4 Brand Virtual", 32, 514, size=15, weight=700, color=ink, family=display_font),
        txt("Z3 Meta", "182 porsi/paket · 34.4 kg ayam", 634, 516, size=12, weight=500, color=slate, family="IBM Plex Mono", width=230, align="right"),
        rect("List Top", 32, 540, 832, 1, fill=hairline),

        # Row 1: Ayam Geprek Kilat + inline slider
        txt("R1 Name", "Ayam Geprek Kilat", 36, 550, size=14, weight=700, color=ink),
        txt("R1 Ch", "ShopeeFood · komisi 28%", 36, 569, size=12, weight=400, color=slate),
        txt("R1 Qty", "57 porsi", 420, 549, size=15, weight=700, color=ink, family="IBM Plex Mono", width=110, align="center"),
        txt("R1 Kg", "8.6 kg ayam", 420, 569, size=11, weight=400, color=slate, width=110, align="center"),
        txt("R1 Prof", "Rp 239.400", 724, 549, size=15, weight=700, color=ink, family="IBM Plex Mono", width=136, align="right"),
        txt("R1 Unit", "Rp 4.200 / porsi", 724, 569, size=11, weight=400, color=slate, width=136, align="right"),
        txt("R1 SlLbl", "Jatah minimal ShopeeFood", 36, 593, size=12, weight=600, color=primary),
        rect("R1 Track", 224, 599, 560, 4, fill="#DCE3E0", radius=99),
        rect("R1 Fill", 224, 599, 280, 4, fill=primary, radius=99),
        txt("R1 Val", "25%", 804, 592, size=12, weight=700, color=primary, family="IBM Plex Mono", width=56, align="right"),
        rect("R1 Line", 32, 620, 832, 1, fill=hairline),

        # Row 2: RiceBowl Bento
        txt("R2 Name", "RiceBowl Bento", 36, 630, size=14, weight=700, color=ink),
        txt("R2 Ch", "GrabFood · komisi 24%", 36, 649, size=12, weight=400, color=slate),
        txt("R2 Qty", "10 porsi", 420, 629, size=15, weight=700, color=ink, family="IBM Plex Mono", width=110, align="center"),
        txt("R2 Kg", "1.5 kg ayam", 420, 649, size=11, weight=400, color=slate, width=110, align="center"),
        txt("R2 Prof", "Rp 89.000", 724, 629, size=15, weight=700, color=ink, family="IBM Plex Mono", width=136, align="right"),
        txt("R2 Unit", "Rp 8.900 / porsi", 724, 649, size=11, weight=400, color=slate, width=136, align="right"),
        rect("R2 Line", 32, 674, 832, 1, fill=hairline),

        # Row 3: Dapur Direct
        txt("R3 Name", "Dapur Direct", 36, 684, size=14, weight=700, color=ink),
        txt("R3 Ch", "Web/WA D2C · biaya 4% · Prioritas margin tertinggi", 36, 703, size=12, weight=500, color=primary),
        txt("R3 Qty", "73 porsi", 420, 683, size=15, weight=700, color=primary, family="IBM Plex Mono", width=110, align="center"),
        txt("R3 Kg", "11.7 kg ayam", 420, 703, size=11, weight=400, color=slate, width=110, align="center"),
        txt("R3 Prof", "Rp 1.058.500", 724, 683, size=15, weight=700, color=ink, family="IBM Plex Mono", width=136, align="right"),
        txt("R3 Unit", "Rp 14.500 / porsi", 724, 703, size=11, weight=400, color=slate, width=136, align="right"),

        # Row 4: Hujan Hemat 2-Pack (Single Warm Apricot Focal Row)
        rect("R4 Warm Row", 20, 728, 856, 84, fill=amber_soft, radius=10),
        txt("R4 Name", "Hujan Hemat 2-Pack", 36, 738, size=14, weight=700, color=amber),
        txt("R4 Ch", "Rescue D2C · biaya 4% · Prioritas batch kritis 14 kg", 36, 757, size=12, weight=600, color=amber),
        txt("R4 Qty", "42 paket", 420, 737, size=15, weight=700, color=amber, family="IBM Plex Mono", width=110, align="center"),
        txt("R4 Kg", "12.6 kg ayam", 420, 757, size=11, weight=500, color=amber, width=110, align="center"),
        txt("R4 Prof", "Rp 680.400", 724, 737, size=15, weight=700, color=amber, family="IBM Plex Mono", width=136, align="right"),
        txt("R4 Unit", "Rp 16.200 / paket", 724, 757, size=11, weight=500, color=amber, width=136, align="right"),
        txt("R4 SlLbl", "Diskon paket penyelamatan", 36, 783, size=12, weight=600, color=amber),
        rect("R4 Track", 224, 789, 560, 4, fill="#EAD3BC", radius=99),
        rect("R4 Fill", 224, 789, 280, 4, fill=amber, radius=99),
        txt("R4 Val", "-15%", 804, 782, size=12, weight=700, color=amber, family="IBM Plex Mono", width=56, align="right"),

        # Quiet Kitchen Sliders Footer
        txt("Lim1 Lbl", "Batas kapasitas penggorengan", 32, 832, size=12, weight=600, color=slate),
        txt("Lim1 Val", "80 / jam", 356, 832, size=12, weight=700, color=primary, family="IBM Plex Mono", width=76, align="right"),
        rect("Lim1 Tr", 32, 858, 400, 4, fill="#DCE3E0", radius=99),
        rect("Lim1 Fl", 32, 858, 160, 4, fill=primary, radius=99),

        txt("Lim2 Lbl", "Cadangan selisih timbang", 464, 832, size=12, weight=600, color=slate),
        txt("Lim2 Val", "8%", 788, 832, size=12, weight=700, color=primary, family="IBM Plex Mono", width=76, align="right"),
        rect("Lim2 Tr", 464, 858, 400, 4, fill="#DCE3E0", radius=99),
        rect("Lim2 Fl", 464, 858, 214, 4, fill=primary, radius=99),

        # ==================== RIGHT PANEL (SINGLE SOFT SURFACE, ONLY 1 EARNED PROMO CARD) ====================
        # Underline Tabs (Zero pill-box container!)
        txt("Tab 1", "Toko Online Live", rx + 32, 180, size=13, weight=700, color=primary),
        rect("Tab 1 Bar", rx + 32, 206, 110, 2, fill=primary),
        txt("Tab 2", "Rapat 3 AI", rx + 168, 180, size=13, weight=500, color=slate),
        pill("Tab 2 Cnt", "3/3", rx + 242, 178, 38, soft, slate, h=20),
        rect("Tabs Hairline", rx + 32, 207, 480, 1, fill=hairline),

        # Store Header (Unboxed)
        txt("St Name", "Dapur Direct · Kemang", rx + 32, 226, size=14, weight=700, color=ink),
        txt("St Sub", "Pesan langsung · Tanpa komisi aplikasi", rx + 32, 246, size=12, weight=400, color=slate),
        pill("St Live", "Live di Toko", rx + 422, 232, 90, primary_soft, primary),

        # The ONE Earned Promo Card
        rect("Promo Card", rx + 32, 282, 480, 164, fill=amber_soft, stroke=amber_line, stroke_weight=1, radius=12),
        pill("Promo Tag", "Promo Hujan -15%", rx + 52, 300, 128, amber, "#FFFFFF"),
        txt("Promo Left", "Tersisa 42 paket", rx + 362, 304, size=12, weight=600, color=amber, family="IBM Plex Mono", width=130, align="right"),
        txt("Promo Title", "Hujan Hemat 2-Pack", rx + 52, 336, size=20, weight=700, color=amber, family=display_font),
        txt("Promo Desc", "2x Ayam Crispy + Nasi + Sambal Dasar hangat siap antar area Kemang.", rx + 52, 368, size=13, weight=400, color=amber, width=440),
        txt("Promo Now", "Rp 57.800", rx + 52, 400, size=22, weight=700, color=amber, family="IBM Plex Mono"),
        txt("Promo Old", "Rp 68.000", rx + 188, 408, size=13, weight=400, color=slate, family="IBM Plex Mono"),

        # Open Key-Value Ojol Quotas (ZERO NESTED BOXES!)
        txt("Q Head", "Batas Kuota Ojol & Direct", rx + 32, 474, size=13, weight=700, color=ink),
        txt("Q Meta", "57 / 10 / 73 porsi", rx + 362, 475, size=12, weight=500, color=primary, family="IBM Plex Mono", width=150, align="right"),
        rect("Q Hair 0", rx + 32, 500, 480, 1, fill=hairline),

        txt("Q1 K", "ShopeeFood · Ayam Geprek Kilat", rx + 32, 514, size=13, weight=500, color=slate),
        txt("Q1 V", "57 porsi", rx + 412, 514, size=13, weight=700, color=ink, family="IBM Plex Mono", width=100, align="right"),
        rect("Q Hair 1", rx + 32, 544, 480, 1, fill=hairline),

        txt("Q2 K", "GrabFood · RiceBowl Bento", rx + 32, 558, size=13, weight=500, color=slate),
        txt("Q2 V", "10 porsi", rx + 412, 558, size=13, weight=700, color=ink, family="IBM Plex Mono", width=100, align="right"),
        rect("Q Hair 2", rx + 32, 588, 480, 1, fill=hairline),

        txt("Q3 K", "Web/WA Direct · Dapur Direct", rx + 32, 602, size=13, weight=600, color=primary),
        txt("Q3 V", "73 porsi", rx + 412, 602, size=13, weight=700, color=primary, family="IBM Plex Mono", width=100, align="right"),
        rect("Q Hair 3", rx + 32, 632, 480, 1, fill=hairline),

        # Clean Left-Bordered WhatsApp Broadcast Draft (ZERO NESTED BOX!)
        txt("WA Head", "Pesan Broadcast WhatsApp", rx + 32, 660, size=13, weight=700, color=ink),
        txt("WA Copy", "Salin pesan", rx + 432, 661, size=12, weight=600, color=primary, width=80, align="right"),
        rect("WA Bar", rx + 32, 690, 3, 74, fill=primary, radius=2),
        txt(
            "WA Quote",
            "Sore warga Kemang! Lagi hujan? Paket Hujan Hemat 2-Pack cuma Rp 57.800 (hemat 15%) langsung dari Dapur Direct Kemang. Stok terbatas 42 paket malam ini!",
            rx + 48, 692, size=13, weight=400, color=ink, width=464, line_height=21,
        ),
    ]

    return {
        "type": "frame",
        "name": title,
        "x": offset_x,
        "y": 0,
        "width": 1440,
        "height": 900,
        "props": {"fill": white, "clip": True},
        "children": children,
    }


def main() -> None:
    DESIGN_DIR.mkdir(parents=True, exist_ok=True)
    artboard_a = build_open_screen(
        title="01: Open Fresh Daylight Studio (De-Boxed Final)",
        offset_x=0,
        white="#FFFFFF",
        mist="#F7F9F8",
        soft="#F1F5F3",
        hairline="#E4EAE7",
        ink="#0F172A",
        slate="#475569",
        primary="#065F46",
        primary_soft="#E6F4EE",
        amber="#8A3D0E",
        amber_soft="#FEF4EA",
        amber_line="#EBC8A4",
        display_font="DM Sans",
    )
    artboard_b = build_open_screen(
        title="02: Open Warm Culinary Atelier (De-Boxed Alt)",
        offset_x=1520,
        white="#FFFDF9",
        mist="#F8F3EB",
        soft="#EFE8DC",
        hairline="#E4DACB",
        ink="#1F1B17",
        slate="#5A534A",
        primary="#164A3B",
        primary_soft="#E4F1EA",
        amber="#8F4D27",
        amber_soft="#FFF0E6",
        amber_line="#E8C6AE",
        display_font="Fraunces",
    )

    script = [
        {"command": "node.create", "params": artboard_a},
        {"command": "node.create", "params": artboard_b},
    ]
    script_path = DESIGN_DIR / "dapur_swarm_stitch_figcraft.json"
    out_file = DESIGN_DIR / "dapur-swarm-stitch.figcraft"
    preview_png = DESIGN_DIR / "dapur-swarm-stitch-preview.png"

    script_path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")

    res = subprocess.run([str(FIGCRAFT_CLI), "run", str(script_path), "--out", str(out_file)], capture_output=True, text=True)
    if res.returncode != 0:
        print("FIGCRAFT FAILED:", res.stderr, res.stdout)
        sys.exit(res.returncode)
    print("Generated:", out_file)

    res2 = subprocess.run([str(FIGCRAFT_CLI), "render", str(out_file), "--out", str(preview_png)], capture_output=True, text=True)
    if res2.returncode == 0:
        print("Rendered preview:", preview_png)


if __name__ == "__main__":
    main()
