# Decoy Font Decoder

[![English](https://img.shields.io/badge/lang-English-blue)](README.md)
[![Tiếng Việt](https://img.shields.io/badge/lang-Tieng_Viet-orange)](README.vi.md)

Giải mã nội dung ẩn bên trong các ảnh hybrid của **Decoy font** - thí nghiệm từ
[Mixfont](https://www.mixfont.com/experiments/decoy-font).

## Ảnh decoy hoạt động thế nào

Một ảnh hybrid xếp hai lớp chồng lên nhau:

- **Tần số cao** - các chữ cái viền sắc nét: nội dung *mồi* bạn đọc khi nhìn gần.
- **Tần số thấp** - các khối chữ mờ: thông điệp *thật* hiện ra khi bạn nheo mắt,
  thu nhỏ hoặc lùi ra xa.

Thị giác AI thường bám vào lớp tiền cảnh sắc nét và đọc nhầm phần mồi, trong khi
người nhìn từ xa lại thấy được lớp mờ.

## Quy trình (`scripts/reveal_decoy.py`)

1. Chuyển xám, mực = 1.
2. Lọc thông thấp Gaussian trong miền Fourier ở nhiều bán kính (sigma 16-36) để
   bỏ nét viền mảnh nhưng giữ khối chữ lớn.
3. Dò các dòng chữ (band) từ profile mực của lớp thông thấp.
4. OCR từng dòng bằng engine OCR có sẵn của Windows qua rất nhiều biến thể tiền
   xử lý (mềm / nhị phân, low-pass / hidden estimate, phóng 2x / 3x) rồi bỏ
   phiếu đa số.
5. Dự phòng: nhận dạng từng chữ cái bằng DP template matching khi OCR không
   thấy gì.
6. Sửa bằng từ điển: các vị trí mà bằng chứng hình dạng mâu thuẫn với phiếu được
   kiểm tra lại, ứng viên "giống từ có nghĩa" nhất thắng
   (vd. `UICEOAY -> NICEDAY` = NICE + DAY).
7. Render chữ đã giải mã khít đúng layout gốc - cùng kích thước canvas, mỗi dòng
   vừa khít vào khung mực của dòng đó.

## Phân tích ngưỡng

Đo trên ảnh test đầu tiên (OCR = Windows.Media.Ocr):

| Tiền xử lý | OCR đọc được |
|---|---|
| grayscale mềm, sigma 20 | `HAPPY HUMA N` (tốt nhất) |
| ngưỡng cứng 0.65 | `HAPPY HUNAN` (đọc M thành N) |
| ngưỡng cứng 0.55 | `HAPPY` (mất từ thứ hai) |
| ngưỡng cứng 0.45 | *không gì cả* |
| sigma >= 28 + ngưỡng cứng bất kỳ | *rỗng* hoặc rác |

Kết luận: ngưỡng cứng phá hỏng độ chính xác của OCR - giữ ảnh xám mềm sau lọc
thông thấp. Nhầm lẫn M/N là lỗi của OCR; bỏ phiếu qua nhiều mức scale sẽ khắc phục.

## Kết quả (chạy hoàn toàn tự động, không gợi ý)

| Thư mục | Thông điệp ẩn |
|---|---|
| `test/`  | **HAPPY HUMAN** |
| `test2/` | **HAVE NICEDAY** |
| `test3/` | **DAVID CITY** |

### test/ - HAPPY HUMAN

| Ảnh gốc (decoy) | Ảnh phân tích cho OCR | Kết quả giải mã |
|---|---|---|
| <img src="test/decoy-font-message.png" width="240"> | <img src="test/ocr_input.png" width="240"> | <img src="test/ocr_result.png" width="240"> |

### test2/ - HAVE NICEDAY

| Ảnh gốc (decoy) | Ảnh phân tích cho OCR | Kết quả giải mã |
|---|---|---|
| <img src="test2/decoy-font-message.png" width="240"> | <img src="test2/ocr_input.png" width="240"> | <img src="test2/ocr_result.png" width="240"> |

### test3/ - DAVID CITY

| Ảnh gốc (decoy) | Ảnh phân tích cho OCR | Kết quả giải mã |
|---|---|---|
| <img src="test3/decoy-font-message.png" width="240"> | <img src="test3/ocr_input.png" width="240"> | <img src="test3/ocr_result.png" width="240"> |

Mỗi thư mục gồm ảnh gốc, `ocr_input.png` (ảnh đã phân tích đưa vào OCR) và
`ocr_result.png` (chữ đã giải mã render đúng layout gốc).

## Cách dùng

```bash
python scripts/reveal_decoy.py                     # giải mã test/
python scripts/reveal_decoy.py --input test2/decoy-font-message.png --outdir test2
python scripts/reveal_decoy.py --text "NỘI DUNG THỦ CÔNG"   # ghi đè kết quả
```

## Yêu cầu

- Python 3 với `Pillow` và `numpy`
- Windows cho bước OCR có sẵn (`scripts/ocr_win.ps1`); bộ đọc dự phòng DP vẫn
  chạy được nếu không có.

## Ghi công

Hình ảnh Decoy font lấy từ thí nghiệm của Mixfont:
<https://www.mixfont.com/experiments/decoy-font>
