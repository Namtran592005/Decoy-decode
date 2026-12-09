"""
reveal_decoy.py - Decode the hidden low-frequency message of ANY hybrid ("decoy") image.

A hybrid image stacks two layers:
  * high frequency (sharp outlines) -> decoy text you read up close ("SORRY ROBOT")
  * low frequency  (blurred shapes)  -> the real hidden message ("HAPPY HUMAN")

Squinting, zooming out or blurring makes the low-frequency layer win.

Pipeline (fully automatic, no hardcoded answer)
-----------------------------------------------
1. Grayscale, ink = 1.
2. For several low-pass radii sigma, Gaussian-filter in the Fourier domain.
3. Detect text bands (lines) from the low-pass ink profile.
4. OCR each band at every sigma with the built-in Windows OCR engine,
   then majority-vote the readings (OCR is noisy, e.g. it swaps M/N).
5. Render the decoded text back into the ORIGINAL image layout:
   same canvas size, each line drawn to fit exactly the ink bounding box
   of its band -> the result overlays the original snugly.

Threshold analysis (decoy-font-message.png, Windows OCR)
--------------------------------------------------------
  sigma=20, soft grayscale ...... "HAPPY HUMA N"   <- best for OCR
  sigma=20, hard threshold 0.65 . "HAPPY HUNAN"     (M misread as N)
  sigma=20, hard threshold 0.55 . "HAPPY"
  sigma=20, hard threshold 0.45 . ""  (nothing)
  sigma>=28, any hard threshold  "" or garbage
=> hard thresholds destroy OCR accuracy; keep the soft grayscale low-pass.
   M/N is an OCR artifact - voting over sigmas recovers "HUMAN".

Usage
-----
    python scripts/reveal_decoy.py
    python scripts/reveal_decoy.py --input path/to/other_test.png
    python scripts/reveal_decoy.py --text "MANUAL ANSWER"   # override decoding

Outputs (written to --outdir, default "test"):
    ocr_input.png  - analyzed image fed to OCR (white bg, soft dark text)
    ocr_result.png - decoded text rendered in the original layout
"""
import argparse
import os
import re
import subprocess
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OCR_PS1 = os.path.join(HERE, "ocr_win.ps1")

# Fonts for the final render (first available wins)
FONTS = [
    r"C:\Windows\Fonts\Nunito-Black.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
]

AUTO_SIGMAS = (16, 20, 24, 28, 32, 36)
ANALYSIS_SIGMA = 20   # best OCR input (see threshold analysis above)


# ---------------------------------------------------------------- image math
def low_pass(ink: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian low-pass implemented exactly in the Fourier domain."""
    f = np.fft.rfft2(ink)
    fy = np.fft.fftfreq(ink.shape[0])[:, None]
    fx = np.fft.rfftfreq(ink.shape[1])[None, :]
    g = np.exp(-2 * (np.pi ** 2) * (sigma ** 2) * (fx ** 2 + fy ** 2))
    return np.fft.irfft2(f * g, s=ink.shape)


def load_ink(path: str) -> np.ndarray:
    return 1.0 - np.asarray(Image.open(path).convert("L"), dtype=np.float64) / 255.0


def normalize(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, None)
    m = x.max()
    return x / m if m > 0 else x


def to_image(layer: np.ndarray, upscale: int = 1) -> Image.Image:
    """Dark where the low-frequency ink is strong, white elsewhere."""
    img = Image.fromarray(((1 - layer) * 255).astype(np.uint8))
    if upscale > 1:
        img = img.resize((img.width * upscale, img.height * upscale), Image.LANCZOS)
    return img


def find_bands(layer: np.ndarray, level: float = 0.30, min_height: int = 20):
    """Runs of rows containing ink -> text lines. Returns [(y0, y1), ...]."""
    rows = (layer > level).any(axis=1)
    bands, y = [], 0
    while y < len(rows):
        if rows[y]:
            y0 = y
            while y < len(rows) and rows[y]:
                y += 1
            if y - y0 >= min_height:
                bands.append((y0, y - 1))
        else:
            y += 1
    return bands


def band_bbox(layer: np.ndarray, band, level: float = 0.50):
    """Tight ink box of a band at half intensity (matches the hidden layer)."""
    y0, y1 = band
    cols = (layer[y0:y1 + 1] > level).any(axis=0)
    xs = np.where(cols)[0]
    sub = layer[y0:y1 + 1] > level
    yy = np.where(sub.any(axis=1))[0]
    return int(xs.min()), y0 + int(yy.min()), int(xs.max()), y0 + int(yy.max())


# ----------------------------------------------------------------------- OCR
def ocr(path: str) -> str:
    """OCR via the built-in Windows OCR engine (no extra installs needed)."""
    path = os.path.abspath(path)  # Windows OCR fails on relative paths
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", OCR_PS1, "-Path", path],
        capture_output=True, text=True)
    out = r.stdout.strip()
    return out.split("]: ", 1)[1] if "]: " in out else ""


def clean(text: str) -> str:
    text = re.sub(r"[^A-Za-z0-9 ]+", " ", text).upper()
    return " ".join(text.split())


def merge_stray_letters(text: str) -> str:
    """SOCR often splits a word: 'HUMA N' -> 'HUMAN'."""
    toks = text.split()
    out = []
    for t in toks:
        if len(t) == 1 and out and len(out[-1]) > 1:
            out[-1] += t
        else:
            out.append(t)
    return " ".join(out)


def decode_band(ink, band, tmpdir) -> tuple:
    """OCR one band with many variants, return (voted_text, all_readings)."""
    readings = []
    for sigma in AUTO_SIGMAS:
        L = normalize(low_pass(ink, sigma))
        O = ink - L                      # sharp outline layer
        hidden = normalize(L - normalize(low_pass(O, sigma)))
        x0, y0, x1, y1 = band_bbox(L, band)
        pad_y = (y1 - y0 + 1) // 2
        pad_x = (x1 - x0 + 1) // 10
        ya, yb = max(0, y0 - pad_y), min(L.shape[0], y1 + 1 + pad_y)
        xa, xb = max(0, x0 - pad_x), min(L.shape[1], x1 + 1 + pad_x)
        for name, layer in (("lp", L), ("hd", hidden)):
            for up in (2, 3):
                part = normalize(layer[ya:yb, xa:xb])  # per-band contrast
                img = to_image(part, upscale=up)
                p = os.path.join(tmpdir, f"_band_{band[0]}_{int(sigma)}_{name}_{up}.png")
                img.save(p)
                r = clean(ocr(p))
                if r:
                    readings.append(merge_stray_letters(r))
    if not readings:
        return "", readings
    counts = Counter(readings)
    best = counts.most_common(1)[0][0]
    # prefer a reading that extends the winner with another word
    for r, _ in counts.most_common():
        if r.startswith(best) and len(r) > len(best):
            best = r
            break
    return best, readings


# ---------------------------------------------------------- fallback: DP OCR
_DP_CACHE = None
_DP_GRID = 24
_DP_CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _norms(v):
    v = v - v.mean()
    n = np.linalg.norm(v)
    return v / n if n else v


def _dp_templates():
    """Rendered glyph templates (vector, aspect) for the DP fallback reader."""
    global _DP_CACHE
    if _DP_CACHE is None:
        vecs, asps, chars = [], [], []
        for fp in FONTS + [r"C:\Windows\Fonts\comicbd.ttf", r"C:\Windows\Fonts\Nunito-ExtraBold.ttf"]:
            try:
                f = ImageFont.truetype(fp, 200)
            except OSError:
                continue
            for c in _DP_CHARSET:
                img = Image.new("L", (400, 300), 0)
                ImageDraw.Draw(img).text((30, 30), c, font=f, fill=255)
                bb = img.getbbox()
                if not bb:
                    continue
                g = img.crop(bb)
                v = _norms(np.asarray(g.resize((_DP_GRID, _DP_GRID), Image.LANCZOS),
                                     dtype=np.float64).ravel() / 255.0)
                vecs.append(v)
                asps.append(g.width / g.height)
                chars.append(c)
        _DP_CACHE = (np.stack(vecs), np.array(asps), chars)
    return _DP_CACHE


def _band_work(layer: np.ndarray, band) -> np.ndarray:
    """Band crop normalized onto a 180-wide working grid, ink = 1."""
    x0, y0, x1, y1 = band_bbox(layer, band)
    crop = layer[y0:y1 + 1, x0:x1 + 1]
    crop = crop / (crop.max() or 1)
    hgt, wid = crop.shape
    ww, hh = 180, max(24, int(hgt * 180 / wid))
    arr = np.asarray(
        Image.fromarray(((1 - crop) * 255).astype(np.uint8)).resize((ww, hh), Image.LANCZOS),
        dtype=np.float64) / 255.0
    return 1.0 - arr  # ink = 1


def _dp_path(work: np.ndarray):
    """DP segmentation over NCC with the glyph set.

    Returns (text, spans) where spans = [(x0, x1, char), ...] per letter.
    """
    T, TASP, CHARS = _dp_templates()
    hh, ww = work.shape
    colink = work.mean(axis=0)

    cache = {}
    def span_vec(xa, wd):
        key = (xa, wd)
        if key not in cache:
            m = work[:, xa:xa + wd]
            v = _norms(np.asarray(
                Image.fromarray((m * 255).astype(np.uint8)).resize((_DP_GRID, _DP_GRID), Image.LANCZOS),
                dtype=np.float64).ravel() / 255.0)
            cache[key] = (v, wd / hh)
        return cache[key]

    minw, maxw = 6, int(hh * 0.95)
    INF = 1e18
    dp = [INF] * (ww + 1)
    back = [None] * (ww + 1)
    dp[0] = 0.0
    for i in range(ww):
        if dp[i] >= INF:
            continue
        for sw in range(4, 30):          # space only over blank columns
            j = i + sw
            if j > ww or colink[i:j].max() > 0.12:
                break
            if dp[i] + 0.30 < dp[j]:
                dp[j] = dp[i] + 0.30
                back[j] = (i, " ")
        for wd in range(minw, maxw + 1):
            j = i + wd
            if j > ww:
                break
            v, asp = span_vec(i, wd)
            sims = T @ v
            apen = np.abs(np.log((asp + 1e-9) / (TASP + 1e-9)))
            k = int(np.argmin((1 - sims) * 1.2 + apen))
            c = dp[i] + (1 - sims[k]) * 1.2 + apen[k]
            if c < dp[j]:
                dp[j] = c
                back[j] = (i, CHARS[k])

    out, spans, j = [], [], ww
    while j > 0 and back[j] is not None:
        i, ch = back[j]
        if ch != " ":
            spans.append((i, j - 1, ch))
        out.append(ch)
        j = i
    out.reverse()
    spans.reverse()
    text = ""
    for ch in out:
        if ch == " ":
            if text and not text.endswith(" "):
                text += " "
        else:
            text += ch
    return text.strip(), spans


def dp_read_band(layer: np.ndarray, band) -> str:
    """Letter-level fallback reader used when OCR returns nothing."""
    text, _ = _dp_path(_band_work(layer, band))
    return text


# ------------------------------------------ dictionary repair of noisy words
_WORDS = None


def _lexicon():
    global _WORDS
    if _WORDS is None:
        fp = os.path.join(HERE, "words_common.txt")
        _WORDS = set()
        if os.path.isfile(fp):
            with open(fp, encoding="utf-8") as f:
                _WORDS = {w.strip().lower() for w in f if w.strip()}
    return _WORDS


def _is_word(w: str) -> bool:
    """Common word, or a compound of two common words (NICEDAY = NICE+DAY)."""
    lex = _lexicon()
    w = w.lower()
    if not w or not lex:
        return False
    return w in lex or any(w[:k] in lex and w[k:] in lex for k in range(3, len(w) - 2))


def repair_word(text: str, layer: np.ndarray, band) -> str:
    """Fix weak letters using glyph evidence plus a common-word prior.

    Blur merges letters that then get confused (N->U, M->P, D->O...). For a
    single-word band: score every position against all glyph templates, try
    the swaps that improve the template score, and keep the most word-like
    combination.
    """
    word = "".join(c for c in text if c != " ")
    if not word.isalpha() or " " in text or len(word) < 2:
        return text
    work = _band_work(layer, band)
    _, spans = _dp_path(work)
    if len(spans) != len(word):
        return text
    T, _TASP, CHARS = _dp_templates()
    idx = {}
    for i, c in enumerate(CHARS):
        idx.setdefault(c, []).append(i)

    scores = []
    for (xa, xb, _c) in spans:
        m = work[:, xa:xb + 1]
        v = _norms(np.asarray(
            Image.fromarray((m * 255).astype(np.uint8)).resize((_DP_GRID, _DP_GRID), Image.LANCZOS),
            dtype=np.float64).ravel() / 255.0)
        scores.append({c: max(float(v @ T[k]) for k in ks) for c, ks in idx.items()})

    def total(s):
        return sum(scores[i][s[i]] for i in range(len(s)))

    swaps = []
    dp_letters = [c for _, _, c in spans]
    for i in range(len(word)):
        alts = {max(_DP_CHARSET, key=lambda c: scores[i][c]), dp_letters[i]}
        for alt in alts:
            if alt != word[i]:
                swaps.append((i, alt))
    swaps = swaps[:8]

    best = word
    best_score = total(word)
    candidates = [word]
    for mask in range(1, 1 << len(swaps)):
        cand = list(word)
        for k, (i, alt) in enumerate(swaps):
            if mask >> k & 1:
                cand[i] = alt
        candidates.append("".join(cand))

    # the word prior is decisive: only ever pick among meaningful words
    valid = [c for c in candidates if _is_word(c)]
    if not valid:
        return word
    return max(valid, key=total)


# -------------------------------------------------------------------- render
def fit_text(img: Image.Image, text: str, bbox) -> None:
    """Draw `text` in black so that it exactly fills `bbox` of `img`."""
    x0, y0, x1, y1 = bbox
    font = None
    for fp in FONTS:
        try:
            font = ImageFont.truetype(fp, 300)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    tmp = Image.new("L", (4000, 800), 0)
    ImageDraw.Draw(tmp).text((60, 60), text, font=font, fill=255)
    bb = tmp.getbbox()
    if not bb:
        return
    glyph = tmp.crop(bb).resize((x1 - x0 + 1, y1 - y0 + 1), Image.LANCZOS)
    img.paste(Image.new("RGB", glyph.size, "black"), (x0, y0), glyph)


# ---------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description="Decode a hybrid decoy image")
    ap.add_argument("--input", default=os.path.join(ROOT, "test", "decoy-font-message.png"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "test"))
    ap.add_argument("--text", default=None,
                    help="override OCR text; use '\\n' for line breaks")
    ap.add_argument("--no-ocr", action="store_true", help="skip OCR decoding")
    args = ap.parse_args()

    if not os.path.isfile(args.input):
        sys.exit(f"input not found: {args.input}")
    os.makedirs(args.outdir, exist_ok=True)

    ink = load_ink(args.input)
    original = Image.open(args.input).convert("RGB")

    # reference bands from the analysis sigma
    ref = normalize(low_pass(ink, ANALYSIS_SIGMA))
    bands = find_bands(ref)

    # 1) analysis image for OCR
    ocr_input = os.path.join(args.outdir, "ocr_input.png")
    to_image(ref, upscale=2).save(ocr_input)
    print(f"wrote {ocr_input}  (sigma={ANALYSIS_SIGMA}, {len(bands)} text band(s))")

    # 2) decode each band
    lines = []
    if args.text is not None:
        lines = [l.strip() for l in args.text.split("\\n")]
    elif not args.no_ocr:
        for i, band in enumerate(bands):
            text, readings = decode_band(ink, band, args.outdir)
            if not text:  # faint / stylized layer: fall back to letter-level DP
                L = normalize(low_pass(ink, 16))
                hidden = normalize(L - normalize(low_pass(ink - L, 16)))
                text = dp_read_band(hidden, band)
                readings = readings + [f"dp:{text}"]
            if text:      # fix blur-merged letters (N->U, M->P...) with word prior
                L = normalize(low_pass(ink, 16))
                hidden = normalize(L - normalize(low_pass(ink - L, 16)))
                fixed = repair_word(text, hidden, band)
                if fixed != text:
                    print(f"  repair: {text!r} -> {fixed!r} (glyph evidence + word prior)")
                    text = fixed
            print(f"band {i} y[{band[0]}-{band[1]}]: {readings} -> voted {text!r}")
            lines.append(text)
        for p in os.listdir(args.outdir):
            if p.startswith("_band_"):
                os.remove(os.path.join(args.outdir, p))
    else:
        sys.exit("--no-ocr needs --text")

    # 3) render in the ORIGINAL layout (same canvas, bands fitted snugly)
    result = Image.new("RGB", original.size, "white")
    for band, text in zip(bands, lines):
        if not text:
            continue
        fit_text(result, text, band_bbox(ref, band))
    result_path = os.path.join(args.outdir, "ocr_result.png")
    result.save(result_path)
    print(f"wrote {result_path}  (decoded: {' / '.join(lines)})")


if __name__ == "__main__":
    main()
