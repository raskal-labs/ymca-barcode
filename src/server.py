#!/usr/bin/env python3
from flask import Flask, request, jsonify, send_file
import subprocess
from pathlib import Path
from db_manager import DatabaseManager
import os

app = Flask(__name__)
REPO_ROOT = Path(__file__).resolve().parent.parent
DB_DIR = REPO_ROOT / ".databases"
CLI_PATH = REPO_ROOT / "src" / "ymca_card_maker.py"
OUT_DIR = REPO_ROOT / "out"

@app.route('/add', methods=['POST'])
def add_member():
    data = request.get_json()
    barcode = data.get('barcode')
    notes = data.get('notes', '')
    assoc = data.get('association', 'vancouver')

    if not barcode:
        return jsonify({"success": False, "error": "No barcode"}), 400

    db = DatabaseManager(str(DB_DIR))
    db.save_barcode(barcode, assoc, notes)
    return jsonify({"success": True, "message": f"Logged {barcode}"})

@app.route('/generate', methods=['GET'])
def generate():
    name = request.args.get('name')
    if not name: return "Missing name", 400
    
    subprocess.run(["python3", str(CLI_PATH), "-n", name], check=True)
    pdfs = sorted(OUT_DIR.glob("*.pdf"), key=os.path.getmtime)
    return send_file(pdfs[-1], as_attachment=True)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
