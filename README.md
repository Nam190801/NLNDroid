# NLNDroid

- **Tên ứng dụng:** NLNDroid
- **Tác giả:** Nguyen Nam
- **Phiên bản:** `1.0.0`
- **Giấy phép:** GNU General Public License v3.0 (`LICENSE`)

NLNDroid là trình quản lý máy ảo **Android 14** gọn nhẹ (giao diện Liquid Glass & fallback Tkinter) hỗ trợ **122 thiết bị** (100 Điện thoại, 12 Tablet, 6 Android TV, 4 Google TV), CH Play, Root, Proxy HTTP/SOCKS5, thu gọn ổ cứng, **sao chép máy hàng loạt**, **xếp lưới giữ nguyên kích thước**, **Macro ghi/phát lặp ngầm**, và **Đồng bộ trực tiếp nhiều tab thời gian thực**.

## Bảo mật & Kết nối mạng
1. **Không gửi dữ liệu thống kê (`analytics.py`):** Đã vô hiệu hóa hoàn toàn Google Analytics / telemetry.
2. **Cập nhật an toàn qua GitHub Releases (`updater.py`):**
   - Chỉ kết nối HTTPS tới `api.github.com`, `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com` (chặn redirect ra ngoài).
   - Bắt buộc kiểm tra mã **SHA-256** (`digest` của GitHub hoặc tệp `SHA256SUMS.txt`) trước khi chạy bộ cài.
   - Không bao giờ tự cài âm thầm — luôn hỏi xác nhận của bạn.
3. **Khóa CSP giao diện (`liquid_glass_ui.py`):** Content-Security-Policy (`default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;`) chặn WebView tự gửi request ra ngoài.
4. **Chỉ tải Android SDK chính chủ Google (`android_setup.py`):** Chỉ cho phép HTTPS tới `dl.google.com` / `dl-ssl.google.com`.
5. **Khóa kết nối nội bộ (`NLNDroid.pyw`, `proxy_bridge.py`, `macro_engine.py`):**
   - `ANDROID_ADB_SERVER_ADDRESS=127.0.0.1`, `ADB_MDNS_AUTO_CONNECT=0`.
   - Proxy bridge chỉ lắng nghe tại `127.0.0.1`.
   - Nút **Test IP** (chỉ khi bạn bấm) dùng **HTTPS có xác thực TLS** (`https://ipwho.is/`).
   - Macro & Đồng bộ dùng ống `adb shell` nội bộ (`shell=False`, có escape an toàn).

## Đóng gói bộ cài Windows & Đẩy lên GitHub

### 1. Cấu hình kho GitHub của bạn (làm 1 lần)
Mở PowerShell tại thư mục dự án và chạy (thay `TEN_USER/TEN_REPO` bằng kho GitHub của bạn):
```powershell
.\installer\build-installer.ps1 -Version "1.0.0" -GithubRepo "TEN_USER/TEN_REPO"
```
File bộ cài sẽ được tạo tại:
- `dist-release\NLNDroid-Setup-1.0.0.exe` (bộ cài có Shortcut Desktop, Start Menu, Uninstaller)
- `dist-release\SHA256SUMS.txt` (mã kiểm tra toàn vẹn cho tính năng tự cập nhật)

*(Hoặc không cần build lại, có thể tạo file `%LOCALAPPDATA%\NLNDroid\github-repo.txt` chứa `TEN_USER/TEN_REPO` để test nhanh.)*

### 2. Phát hành bản mới tự động lên GitHub Releases
Mỗi khi có bản mới (ví dụ `1.0.1`), chỉ cần tạo tag `v1.0.1` và đẩy lên GitHub:
```bash
git tag v1.0.1
git push origin main --tags
```
Workflow [release-windows.yml](.github/workflows/release-windows.yml) sẽ **tự động build `NLNDroid-Setup-1.0.1.exe` + `SHA256SUMS.txt` và tạo bản Release**. Trong ứng dụng NLNDroid, người dùng chỉ cần bấm **`Cập nhật`** là app sẽ tự phát hiện bản mới, tải về và xác thực SHA-256 trước khi cài đặt.

## Chạy trực tiếp từ mã nguồn
```powershell
# Hoặc nhấp đúp Run-NLNDroid.bat
python NLNDroid.pyw
```

## Giấy phép & Ghi nhận mã nguồn mở
Bản quyền chỉnh sửa & phát triển **NLNDroid**: © 2026 **Nguyen Nam**.  
Dự án phát hành theo giấy phép **GNU General Public License v3.0 (GPL-3.0)** (xem tệp `LICENSE`), dựa trên mã nguồn mở GPL-3.0 ban đầu từ `svfuns/Vietdroid`.
