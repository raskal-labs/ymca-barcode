#!/usr/bin/env python3
"""
YMCA Card Maker CLI v1.8 (Linux Native + Registry Search)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple, List, Union, Optional

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import mm, inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from svglib.svglib import svg2rlg
from reportlab.graphics import renderPDF

VERSION = "1.8"

# --- PATH DETECTION ---
def get_app_dir() -> Path:
    if getattr(sys, 'frozen', False): return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent

APP_DIR = get_app_dir()
USER_CONFIG_DEFAULT = APP_DIR / '.user_config.json'
PROFILE_DEFAULT = APP_DIR / 'profiles' / 'ymca.json'
DB_DIR = APP_DIR / ".databases"

@dataclass
class Paths:
    zint_exe: Path
    ocrb_ttf: Path
    out_dir: Path
    gen_dir: Path

# --- GEOMETRY & STYLES ---
PAGE_SIZE_LETTER = letter
CARD_W, CARD_H, CARD_RADIUS = 85.60 * mm, 53.98 * mm, 3.0 * mm

# Adjusted for a tighter Vancouver look
URL_BASELINE_FROM_TOP = 10.5 * mm 
TITLE_BASELINE_FROM_TOP = 18.5 * mm
HEADER_FONT_NAME, HEADER_TITLE_FONT_NAME = "Helvetica", "Helvetica-Bold"
URL_FONT_SIZE_PT, TITLE_FONT_SIZE_PT = 12, 12

BARCODE_BOTTOM_FROM_BOTTOM = 5.5 * mm
BARCODE_HEIGHT, BARCODE_WIDTH = 13.0 * mm, 59.2 * mm
BOTTOM_TEXT_BASELINE_FROM_BOTTOM, BOTTOM_TEXT_SIZE_PT = 3.0 * mm, 6

HOLE_DIAMETER = 6.0 * mm
HOLE_Y_FROM_TOP = 24.0 * mm
HOLE_X1_FROM_LEFT, HOLE_X2_FROM_LEFT = 17.0 * mm, 30.0 * mm

COLS, ROWS = 2, 3
C39_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%"

# --- UTILS ---
def mod43_check_digit(data: str) -> str:
    clean = data.upper().replace("*", "")
    s = sum(C39_CHARS.index(ch) for ch in clean)
    return C39_CHARS[s % 43]

def safe_filename(s: str) -> str:
    s2 = re.sub(r"[^A-Za-z0-9._-]+", "_", s.strip())
    return s2[:120] if len(s2) > 120 else s2

def load_json_if_exists(p: Path) -> dict:
    if p and p.exists(): return json.loads(p.read_text(encoding="utf-8-sig"))
    return {}

def detect_zint_exe() -> Optional[Path]:
    which = shutil.which("zint")
    if which: return Path(which)
    candidates = [APP_DIR / "zint-2.12.0" / "zint.exe", APP_DIR / "zint.exe"]
    for c in candidates:
        if c.exists(): return c
    return None

def detect_ocrb_font() -> Optional[Path]:
    candidates = [APP_DIR / "assets" / "fonts" / "OCR-B.ttf", APP_DIR / "font" / "OCR-B.ttf"]
    for c in candidates:
        if c.exists(): return c
    return None

def merge_paths(cli_args: argparse.Namespace) -> Paths:
    user_cfg = load_json_if_exists(USER_CONFIG_DEFAULT)
    
    zint_str = cli_args.zint_exe or user_cfg.get("zint_exe", "")
    zint = Path(zint_str) if zint_str else detect_zint_exe()
    if not zint or not zint.exists(): raise FileNotFoundError("Cannot find zint binary.")

    font_str = cli_args.ocrb_ttf or user_cfg.get("ocrb_ttf", "")
    font = Path(font_str) if font_str else detect_ocrb_font()
    if not font or not font.exists(): raise FileNotFoundError("Cannot find OCR-B font.")

    out_dir = Path(cli_args.out_dir or user_cfg.get("out_dir", "out"))
    gen_dir = Path(cli_args.gen_dir or user_cfg.get("gen_dir", ".gen_barcodes"))
    if not out_dir.is_absolute(): out_dir = (APP_DIR / out_dir).resolve()
    if not gen_dir.is_absolute(): gen_dir = (APP_DIR / gen_dir).resolve()

    return Paths(zint_exe=zint, ocrb_ttf=font, out_dir=out_dir, gen_dir=gen_dir)

# --- DRAWING LOGIC ---
def register_ocrb(font_path: Path) -> str:
    name = "OCRB"
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(font_path)))
    return name

def draw_ymca_card(c: canvas.Canvas, x: float, y: float, svg_path: Path, bottom_text: str, ocrb_font: str, holes_enabled: bool, header_url: str, header_title: str) -> None:
    # Card Body
    c.setLineWidth(0.5)
    c.roundRect(x, y, CARD_W, CARD_H, CARD_RADIUS, stroke=1, fill=0)
    # Header
    c.setFont(HEADER_FONT_NAME, URL_FONT_SIZE_PT)
    c.drawCentredString(x + CARD_W / 2.0, y + CARD_H - URL_BASELINE_FROM_TOP, header_url)
    c.setFont(HEADER_TITLE_FONT_NAME, TITLE_FONT_SIZE_PT)
    c.drawCentredString(x + CARD_W / 2.0, y + CARD_H - TITLE_BASELINE_FROM_TOP, header_title)
    # Holes
    if holes_enabled:
        c.setLineWidth(0.8)
        cy = y + CARD_H - HOLE_Y_FROM_TOP
        c.circle(x + HOLE_X1_FROM_LEFT, cy, HOLE_DIAMETER/2, stroke=1, fill=0)
        c.circle(x + HOLE_X2_FROM_LEFT, cy, HOLE_DIAMETER/2, stroke=1, fill=0)
    # Barcode
    drawing = svg2rlg(str(svg_path))
    drawing.scale(BARCODE_WIDTH / drawing.width, BARCODE_HEIGHT / drawing.height)
    renderPDF.draw(drawing, c, x + (CARD_W - BARCODE_WIDTH) / 2.0, y + BARCODE_BOTTOM_FROM_BOTTOM)
    # Bottom Text
    c.setFont(ocrb_font, BOTTOM_TEXT_SIZE_PT)
    c.drawCentredString(x + CARD_W / 2.0, y + BOTTOM_TEXT_BASELINE_FROM_BOTTOM, bottom_text)

# --- REPORTS ---
def _batch_6up_report(paths: Paths, raw_list: List[str], report_type: str, checksum: bool, plus: bool, holes: bool, header_url: str, header_title: str, timestamp: bool) -> Path:
    import datetime
    stem = f"batch_{report_type}" if len(raw_list) > 1 else f"{safe_filename(raw_list[0])}_{report_type}"
    out = paths.out_dir / f"{stem}_{datetime.datetime.now().strftime('%H%M%S')}.pdf" if timestamp else paths.out_dir / f"{stem}.pdf"
    
    c = canvas.Canvas(str(out), pagesize=PAGE_SIZE_LETTER)
    ocrb = register_ocrb(paths.ocrb_ttf)
    
    margin_x, margin_top, gap_x, gap_y = 12*mm, 12*mm, 12*mm, 18*mm
    start_y = PAGE_SIZE_LETTER[1] - margin_top - CARD_H

    for i, raw in enumerate(raw_list[:6]):
        row, col = i // 2, i % 2
        x, y = margin_x + col * (CARD_W + gap_x), start_y - row * (CARD_H + gap_y)
        
        # 'Mixed' Logic: Right column gets checksums
        active_checksum = True if (col == 1) else checksum
        data, bottom = raw.upper(), raw.upper()
        if plus: data = "+" + data
        if active_checksum:
            cd = mod43_check_digit(data)
            data, bottom = data + cd, bottom + cd

        svg = paths.gen_dir / f"{safe_filename(data)}.svg"
        if not svg.exists():
            subprocess.run([str(paths.zint_exe), "-b", "8", "-d", data, "--output", str(svg), "--filetype", "SVG", "--notext"], check=True)
        
        draw_ymca_card(c, x, y, svg, bottom, ocrb, holes, header_url, header_title)
    
    c.save()
    return out

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("-d", "--data", default="")
    p.add_argument("-n", "--name", help="Search registry by name")
    p.add_argument("-r", "--report", default="ymca_letter_6")
    p.add_argument("--plus", action="store_true")
    p.add_argument("--no-holes", action="store_true")
    p.add_argument("--zint-exe", default="")
    p.add_argument("--ocrb-ttf", default="")
    p.add_argument("--out-dir", default="")
    p.add_argument("--gen-dir", default="")
    args = p.parse_args()

    paths = merge_paths(args)
    user_cfg = load_json_if_exists(USER_CONFIG_DEFAULT)
    
    # 1. Resolve Barcode
    barcode = args.data
    if args.name:
        from db_manager import DatabaseManager
        db = DatabaseManager(str(DB_DIR))
        matches = db.find_by_query(args.name)
        if not matches:
            print(f"No match for '{args.name}'"); return 1
        barcode = matches[0]['barcode']
        print(f"[*] Found: {barcode} ({matches[0]['notes']})")
    
    if not barcode: barcode = user_cfg.get("default_code", "YGVPL0123456")

    # 2. Resolve Headers
    url = user_cfg.get("header_url", "gv.ymca.ca")
    title = user_cfg.get("header_title", "YMCA BC")

    # 3. Generate
    if args.report == "ymca_letter_6":
        out = _batch_6up_report(paths, [barcode]*6, "ymca_letter_6", False, args.plus, not args.no_holes, url, title, True)
        print(f"Created: {out}")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
