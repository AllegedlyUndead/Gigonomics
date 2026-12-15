import importlib.util
import os
import re
import shutil
from datetime import date, timedelta

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

MONEY_RE = re.compile(r"(?<![\w.])[$S§]\s?(\d{1,3}(?:,\d{3})*\.\d{2}|\d{1,4}(?:\.\d{2})?)(?!\d)")
MILES_RE = re.compile(r"(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:mi\b|mi\.|miles?\b)", re.I)
TIME_RANGE_RE = re.compile(
    r"(\d{1,2})(?:[:.](\d{2}))?\s*([ap])\.?\s?m\.?\s*(?:-|–|—|to)\s*(\d{1,2})(?:[:.](\d{2}))?\s*([ap])\.?\s?m\.?", re.I)
HM_RE = re.compile(r"(\d{1,2})\s*(?:h|hr|hrs|hour|hours)\b\.?\s*(?:(\d{1,2})\s*(?:m|min|mins|minutes)\b)?", re.I)
DEC_HOURS_RE = re.compile(r"(\d{1,2}(?:\.\d{1,2}))\s*(?:h|hr|hrs|hours)\b", re.I)
MIN_RE = re.compile(r"(?<![\d:])(\d{2,3})\s*(?:min|mins|minutes)\b", re.I)
MONTH_DATE_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s*(\d{4}))?", re.I)
NUM_DATE_RE = re.compile(r"(?<![\d/$.])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d/])")

PLATFORM_WORDS = [
    ("ubereats", ["uber eats", "ubereats"]),
    ("doordash", ["doordash", "door dash", "dasher"]),
    ("veho", ["veho"]),
    ("grubhub", ["grubhub"]),
    ("instacart", ["instacart"]),
    ("shipt", ["shipt"]),
    ("roadie", ["roadie"]),
    ("gopuff", ["gopuff", "go puff"]),
    ("lyft", ["lyft"]),
    ("spark", ["spark", "walmart"]),
    ("flex", ["amazon flex", "flex", "amazon"]),
    ("uber", ["uber"]),
]

TOTAL_WORDS = ("total", "you earned", "earnings", "trip earnings", "estimated pay", "est. pay", "you made", "paid")
BASE_WORDS = ("base", "offer", "delivery pay", "trip pay")
TIP_WORDS = ("tip",)


def _money(s):
    return float(s.replace(",", ""))


def _amounts(line):
    return [_money(m) for m in MONEY_RE.findall(line)]


def _to_24h(h, m, ap):
    h, m = int(h) % 12, int(m or 0)
    if ap.lower() == "p":
        h += 12
    return h, m


def parse_text(text, today=None):
    today = today or date.today()
    out = {"found": []}
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    low = text.lower()

    for key, words in PLATFORM_WORDS:
        if any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in words):
            out["platform"] = key
            break
    else:
        if re.search(r"\bblock\b", low):
            out["platform"] = "flex"
    if "platform" in out:
        out["found"].append("platform")

    total = base = tips = None
    for i, ln in enumerate(lines):
        l = ln.lower()
        amts = _amounts(ln)
        if not amts and i + 1 < len(lines) and not any(w in lines[i + 1].lower() for w in TOTAL_WORDS + BASE_WORDS + TIP_WORDS):
            nxt = _amounts(lines[i + 1])
            amts = nxt if any(w in l for w in TOTAL_WORDS + BASE_WORDS + TIP_WORDS) else []
        if not amts:
            continue
        if any(w in l for w in TOTAL_WORDS) and "subtotal" not in l:
            total = max(amts) if total is None else max(total, max(amts))
            out["gross_labelled"] = True
        elif any(w in l for w in TIP_WORDS):
            tips = (tips or 0) + amts[-1]
        elif any(w in l for w in BASE_WORDS):
            base = (base or 0) + amts[-1]
    if total is None and base is not None:
        total = base + (tips or 0)
    if total is None:
        all_amts = [a for ln in lines for a in _amounts(ln)]
        if all_amts:
            total = max(all_amts)
    if total is not None:
        out["gross"] = round(total, 2)
        out["found"].append("gross")
    if tips:
        out["tips"] = round(tips, 2)

    miles_total, miles_all = None, []
    for ln in lines:
        vals = [float(v.replace(",", ".")) for v in MILES_RE.findall(ln)]
        miles_all += vals
        if vals and "total" in ln.lower():
            miles_total = max(vals)
    miles = miles_total if miles_total is not None else (max(miles_all) if miles_all else None)
    if miles is not None and 0 < miles < 1000:
        out["miles"] = round(miles, 1)
        out["found"].append("miles")

    m = TIME_RANGE_RE.search(text)
    if m:
        sh, sm = _to_24h(m.group(1), m.group(2), m.group(3))
        eh, em = _to_24h(m.group(4), m.group(5), m.group(6))
        mins = (eh * 60 + em) - (sh * 60 + sm)
        if mins <= 0:
            mins += 24 * 60
        if 0 < mins <= 14 * 60:
            out["start_time"] = f"{sh:02d}:{sm:02d}"
            out["end_time"] = f"{eh:02d}:{em:02d}"
            out["hours"] = round(mins / 60, 2)
            out["found"].append("hours")
    if "hours" not in out:
        hours = None
        dm = DEC_HOURS_RE.search(text)
        hm = HM_RE.search(text)
        mm = MIN_RE.search(text)
        if dm:
            hours = float(dm.group(1))
        elif hm:
            hours = int(hm.group(1)) + int(hm.group(2) or 0) / 60
        elif mm:
            hours = int(mm.group(1)) / 60
        if hours and 0 < hours <= 14:
            out["hours"] = round(hours, 2)
            out["found"].append("hours")

    d = None
    if re.search(r"\byesterday\b", low):
        d = today - timedelta(days=1)
    elif re.search(r"\btoday\b", low):
        d = today
    else:
        mdm = MONTH_DATE_RE.search(text)
        if mdm:
            try:
                year = int(mdm.group(3)) if mdm.group(3) else today.year
                d = date(year, MONTHS[mdm.group(1).lower()[:3]], int(mdm.group(2)))
                if not mdm.group(3) and d > today + timedelta(days=1):
                    d = d.replace(year=year - 1)
            except ValueError:
                d = None
        if d is None:
            for nm in NUM_DATE_RE.finditer(text):
                try:
                    mo, dy = int(nm.group(1)), int(nm.group(2))
                    yr = nm.group(3)
                    year = (int(yr) + 2000 if len(yr) == 2 else int(yr)) if yr else today.year
                    d = date(year, mo, dy)
                    if not yr and d > today + timedelta(days=1):
                        d = d.replace(year=year - 1)
                    break
                except ValueError:
                    continue
    if d:
        out["work_date"] = d.isoformat()
        out["found"].append("date")
    return out


def _find_tesseract():
    cmd = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if cmd:
        return cmd
    for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              "/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract"):
        if os.path.exists(p):
            return p
    return None


def ocr_available():
    return importlib.util.find_spec("pytesseract") is not None and _find_tesseract() is not None


def read_image(path):
    try:
        import pytesseract
        from PIL import Image, ImageOps, ImageStat
    except ImportError as e:
        raise RuntimeError("pytesseract / Pillow aren't installed (pip install -r requirements.txt).") from e
    cmd = _find_tesseract()
    if not cmd:
        raise RuntimeError("Tesseract OCR isn't installed. See the README for how to install it.")
    pytesseract.pytesseract.tesseract_cmd = cmd

    base = ImageOps.exif_transpose(Image.open(path)).convert("L")
    if ImageStat.Stat(base).mean[0] < 110:
        base = ImageOps.invert(base)
    base = ImageOps.autocontrast(base)

    def sized(width):
        s = width / base.width
        img = base.resize((int(base.width * s), int(base.height * s)), Image.LANCZOS) if s != 1 else base
        return ImageOps.expand(img, 40, fill=255)

    best = None
    for width, psm in ((1400, 4), (1000, 4), (1400, 11)):
        text = pytesseract.image_to_string(sized(width), config=f"--psm {psm}")
        fields = parse_text(text)
        score = len(fields["found"]) + (1 if fields.get("gross_labelled") else 0)
        if best is None or score > best[0]:
            best = (score, text, fields)
        if score >= 6:
            break
    _, text, fields = best
    fields.pop("gross_labelled", None)
    return text, fields
