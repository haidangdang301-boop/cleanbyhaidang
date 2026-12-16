# clean by haidang

Ứng dụng dọn file rác, file tạm và tàn dư ứng dụng đã gỡ trên **toàn bộ các ổ đĩa** (`C:\`, `D:\`, `E:\`...) với giao diện & âm thanh **Hello Kitty**, chỉ xóa bằng cách chuyển vào **Recycle Bin**.

Mã nguồn được phát hành mở theo giấy phép **[MIT License](LICENSE)** — bất kỳ ai tải về đều có quyền xem, chỉnh sửa, tùy biến và đóng gói lại tự do.

## Tải & Cài đặt (cho người dùng cuối)
1. Tải file **`clean by haidang Setup.exe`** từ mục **Releases** trên GitHub.
2. Nhấn đúp để cài đặt (tạo icon Hello Kitty trên **Desktop** & **Start Menu**, có mục gỡ cài đặt trong Windows Settings).
3. Nếu máy hiện thông báo **Windows protected your PC (SmartScreen)** do file chưa ký chứng chỉ thương mại, bấm **More info → Run anyway**.

## Tải về để chỉnh sửa & tự chạy từ mã nguồn
Yêu cầu: Windows + Python 3.10+ (khuyên dùng Python 3.13).

```powershell
git clone https://github.com/<ten-github-cua-ban>/<ten-repo>.git
cd <ten-repo>
pip install -r requirements.txt
python main.py
```

Chạy kiểm thử đơn vị (unit tests):
```powershell
python -m unittest discover -s tests -v
```

Tự build lại bộ cài đặt `dist\clean by haidang Setup.exe` (yêu cầu đã cài Inno Setup 6/7):
```powershell
.\scripts\build_release.ps1
```

## Cấu trúc mã nguồn
- `main.py` — Điểm khởi chạy GUI & chế độ CLI (`--scan-only`, `--drive`, `--no-splash`)
- `clean_scan/scanner.py` — Bộ quét đa ổ đĩa & quy tắc bảo vệ hệ thống
- `clean_scan/installed_apps.py` — Nhận diện ứng dụng đang cài qua Registry, Program Files, Appx, Scoop
- `clean_scan/recycle_bin.py` — Chuyển file vào Recycle Bin qua WinAPI `SHFileOperationW` & nâng quyền UAC
- `clean_scan/sound.py` — Phát âm thanh `.wav` Hello Kitty không chặn giao diện
- `clean_scan/ui.py` — Giao diện Hello Kitty 3D, splash animation, overlay chờ & ăn mừng
- `assets/` — Icon `.ico`/`.png`, sprite 3D tách nền & file âm thanh `.wav`
- `installer/clean_by_haidang.iss` — Script Inno Setup tạo `clean by haidang Setup.exe`
- `.github/workflows/release.yml` — GitHub Actions tự động test, build và phát hành khi đẩy tag `v*`

## Giấy phép
[MIT License](LICENSE)
