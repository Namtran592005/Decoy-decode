# Decoy Font Decoder

[![English](https://img.shields.io/badge/lang-English-blue)](README.md)
[![Tiếng Việt](https://img.shields.io/badge/lang-Tieng_Viet-orange)](README.vi.md)

Decoding the hidden message inside **Decoy font** hybrid images, the experiment
from [Mixfont](https://www.mixfont.com/experiments/decoy-font).

## How a decoy image works

A hybrid image stacks two layers on top of each other:

- **High frequency** - sharp outlined letters: the *decoy* text you read up close.
- **Low frequency** - blurred block letters: the *real* message that appears
  when you squint, zoom out or blur the picture.

AI vision tends to lock onto the sharp foreground and misread the decoy, while
humans at a distance perceive the blurred layer.

## Pipeline (`scripts/reveal_decoy.py`)

1. Grayscale, ink = 1.
2. Gaussian low-pass in the Fourier domain at several radii (sigma 16-36) to
   drop the thin outlines while keeping the big letter shapes.
3. Text-line (band) detection from the low-pass ink profile.
4. OCR every band with the built-in Windows OCR engine over many
   pre-processing variants (soft / binarized, low-pass / hidden estimate,
   2x / 3x upscale) and majority-vote the readings.
5. Letter-level DP fallback (template matching over rendered glyphs) when OCR
   sees nothing at all.
6. Dictionary repair: positions whose glyph evidence contradicts the vote are
   re-checked, and the most word-like candidate wins
   (e.g. `UICEOAY -> NICEDAY` = NICE + DAY).
7. Render the decoded text snugly into the original layout - same canvas, each
   line fitted exactly into its band's ink box.

## Threshold analysis

Measured on the first test image (OCR = Windows.Media.Ocr):

| Pre-processing | OCR reads |
|---|---|
| soft grayscale low-pass, sigma 20 | `HAPPY HUMA N` (best) |
| hard threshold 0.65 | `HAPPY HUNAN` (M misread as N) |
| hard threshold 0.55 | `HAPPY` (second word lost) |
| hard threshold 0.45 | *nothing* |
| sigma >= 28 + any hard threshold | *nothing* or garbage |

Conclusion: hard thresholds destroy OCR accuracy - keep the soft grayscale
low-pass. The M/N confusion is an OCR artifact; voting across scales recovers it.

## Results (fully automatic, no hints)

| Folder | Hidden message |
|---|---|
| `test/`  | **HAPPY HUMAN** |
| `test2/` | **HAVE NICEDAY** |
| `test3/` | **DAVID CITY** |

### test/ - HAPPY HUMAN

| Original (decoy) | Analyzed for OCR | Decoded |
|---|---|---|
| <img src="test/decoy-font-message.png" width="240"> | <img src="test/ocr_input.png" width="240"> | <img src="test/ocr_result.png" width="240"> |

### test2/ - HAVE NICEDAY

| Original (decoy) | Analyzed for OCR | Decoded |
|---|---|---|
| <img src="test2/decoy-font-message.png" width="240"> | <img src="test2/ocr_input.png" width="240"> | <img src="test2/ocr_result.png" width="240"> |

### test3/ - DAVID CITY

| Original (decoy) | Analyzed for OCR | Decoded |
|---|---|---|
| <img src="test3/decoy-font-message.png" width="240"> | <img src="test3/ocr_input.png" width="240"> | <img src="test3/ocr_result.png" width="240"> |

Each folder contains the original image, `ocr_input.png` (the analyzed image fed
to OCR) and `ocr_result.png` (the decoded text rendered in the original layout).

## Usage

```bash
python scripts/reveal_decoy.py                     # decode test/
python scripts/reveal_decoy.py --input test2/decoy-font-message.png --outdir test2
python scripts/reveal_decoy.py --text "MANUAL ANSWER"   # override decoding
```

## Requirements

- Python 3 with `Pillow` and `numpy`
- Windows for the built-in OCR step (`scripts/ocr_win.ps1`); the DP fallback
  works without it.

## Credits

Decoy font images from the Mixfont experiments:
<https://www.mixfont.com/experiments/decoy-font>
