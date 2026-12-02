"""Embed the latest public price data into the static website."""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).parent
html = (ROOT / "index.html").read_text(encoding="utf-8")
data = json.loads((ROOT / "prices.json").read_text(encoding="utf-8"))
payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
pattern = re.compile(r"fetch\('prices\.json'.*?\.catch\([^\n]*\);", re.S)
if not pattern.search(html):
    raise SystemExit("build.py: could not find the prices.json fetch block in index.html")
html = pattern.sub(lambda _: f"P={payload};draw();", html, count=1)

site = ROOT / "site"
site.mkdir(exist_ok=True)
(site / "index.html").write_text(html, encoding="utf-8")
print(f"Built public site/index.html with auction data for {data.get('updated')}")
