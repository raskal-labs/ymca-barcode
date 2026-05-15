import json
import shutil
import sys
from pathlib import Path
from dataclasses import dataclass

def get_app_dir() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent

APP_DIR = get_app_dir()

@dataclass
class Paths:
    zint_exe: Path
    ocrb_ttf: Path
    out_dir: Path
    gen_dir: Path

def detect_zint_exe() -> Path:
    # First, check the system PATH (Linux/Mac)
    zint_path = shutil.which("zint")
    if zint_path:
        return Path(zint_path)
    
    # Second, check local vendor folders (Windows fallback)
    candidates = [
        APP_DIR / "zint-2.12.0" / "zint.exe",
        APP_DIR / "zint.exe",
    ]
    for c in candidates:
        if c.exists(): return c
    
    raise FileNotFoundError("Zint not found. Install via 'apt install zint' or place in project root.")

def detect_ocrb_font() -> Path:
    candidates = [
        APP_DIR / "assets" / "fonts" / "OCR-B.ttf",
        APP_DIR / "font" / "OCR-B.ttf",
    ]
    for c in candidates:
        if c.exists(): return c
    raise FileNotFoundError("OCR-B font missing from assets/fonts/")

def get_paths(user_cfg: dict) -> Paths:
    # Use config if provided, otherwise auto-detect
    zint = Path(user_cfg.get("zint_exe", "")) if user_cfg.get("zint_exe") else detect_zint_exe()
    font = Path(user_cfg.get("ocrb_ttf", "")) if user_cfg.get("ocrb_ttf") else detect_ocrb_font()
    
    out_dir = APP_DIR / user_cfg.get("out_dir", "out")
    gen_dir = APP_DIR / user_cfg.get("gen_dir", ".gen_barcodes")
    
    out_dir.mkdir(exist_ok=True)
    gen_dir.mkdir(exist_ok=True)

    return Paths(zint_exe=zint, ocrb_ttf=font, out_dir=out_dir, gen_dir=gen_dir)
