"""Render docs/PRD.md to docs/PRD.html (print-ready, one A4 page). Needs pandoc.
Print docs/PRD.html to PDF from any browser (A4, default margins off) to get docs/PRD.pdf."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = """@page { size: A4; margin: 13mm 15mm; }
body { font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 9.6pt; line-height: 1.36; color:#1a1a1a; }
h1 { font-size: 15pt; margin: 0 0 3px; } h2 { font-size: 10.8pt; margin: 9px 0 3px; border-bottom: 1px solid #ccc; padding-bottom:1px }
p { margin: 3px 0; } ul,ol { margin: 2px 0; padding-left: 17px; } li { margin: 1px 0; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; margin: 3px 0; }
th, td { border: 0.6pt solid #bbb; padding: 2px 5px; text-align: left; } th { background: #f1f1f1; }"""
COLS = '<colgroup><col style="width:22%"/><col style="width:15%"/><col style="width:15%"/><col style="width:48%"/></colgroup>'

body = subprocess.run(["pandoc", str(ROOT / "docs" / "PRD.md"), "-t", "html"], capture_output=True, text=True, check=True).stdout
body = re.sub(r"<colgroup>.*?</colgroup>", COLS, body, flags=re.S)
(ROOT / "docs" / "PRD.html").write_text(f'<!doctype html><html><head><meta charset="utf-8"><title>HubPulse PRD</title>'
                                        f'<style>{CSS}</style></head><body>{body}</body></html>')
print(ROOT / "docs" / "PRD.html")
