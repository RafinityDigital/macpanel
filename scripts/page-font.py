"""Writes cli/labcli/pagefont.py: Archivo 600 with only the letters that a title needs, for the pages that nginx shows itself (cli/labcli/pages.py).

Such a page has to be one piece, because a blocked visitor cannot load a second file either. Run it again only when a title needs another character:
    cd ui && pnpm install && cd .. && uv run --with fonttools --with brotli python scripts/page-font.py"""

import base64
import io
import string
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "ui/node_modules/@fontsource/archivo/files/archivo-latin-600-normal.woff2"
CHARS = string.ascii_letters + string.digits + " .,?'-"

font = TTFont(SRC)
opts = subset.Options(flavor="woff2", layout_features=["kern", "liga"], hinting=False, desubroutinize=True)
s = subset.Subsetter(opts)
s.populate(text=CHARS)
s.subset(font)
out = io.BytesIO()
font.flavor = "woff2"
font.save(out)
text = base64.b64encode(out.getvalue()).decode()
rows = [text[i : i + 150] for i in range(0, len(text), 150)]
(ROOT / "cli/labcli/pagefont.py").write_text(
    '"""Archivo 600 (SIL Open Font License, see THIRD_PARTY_NOTICES.md), reduced to letters and digits. Written by scripts/page-font.py."""\n\nWOFF2 = (\n'
    + "".join(f'    "{r}"\n' for r in rows)
    + ")\n"
)
print(len(out.getvalue()), "bytes,", len(text), "characters")
