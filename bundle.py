"""Print a self-contained dashboard module for an inline Lovelace resource."""
from pathlib import Path

frontend = Path(__file__).resolve().parent / "custom_components" / "climate_schedule" / "frontend"
card = (frontend / "card.js").read_text()
style = (frontend / "style.css").read_text()
link = """<link rel="stylesheet" href="${new URL('style.css',import.meta.url)}">"""
if card.count(link) != 1 or "`" in style or "${" in style:
    raise ValueError("Review the stylesheet and card template before bundling.")
print(card.replace(link, f"<style>{style}</style>"), end="")
