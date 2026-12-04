# Plan A: 30GB + Gmail Add On -> AI Ultra

Công cụ chuyên dụng theo quy trình 3 giai đoạn trên Google Play Billing 9.1.0:

1. `initial`: `g1.30gb + g1.workspace_addon`
2. `add-ultra`: giữ 30GB, thay thế Gmail Add On bằng `g1.ai.pro` (`WITHOUT_PRORATION` cấp Item)
3. `strip-base`: gỡ bỏ 30GB, chỉ giữ lại `g1.ai.pro`

Script chỉ mở hộp thoại thanh toán của Play, **tuyệt đối không tự động bấm đăng ký**. Ở mỗi bước, sau khi bạn tự kiểm tra và mua xong thì nhập `y`; script chỉ đi tiếp khi tra cứu thấy đơn mới khớp hoàn toàn danh sách gói.

Xem hướng dẫn chi tiết cho người dùng Windows tại [HUONG_DAN_SU_DUNG.md](HUONG_DAN_SU_DUNG.md).

## Môi trường yêu cầu

- Python 3.9+
- Điện thoại Android hoặc giả lập MuMu đã root và bật ADB debugging
- Thiết bị đã đăng nhập tài khoản Google mục tiêu và mở được Play Store, Google One
- Tài khoản đã liên kết phương thức thanh toán; trước khi bắt đầu `initial` không được có sẵn gói Google One đang hoạt động
- Máy tính đã cài `adb`; hoặc chỉ định `adb.exe` qua biến `ADB_PATH`

Cài thư viện Python:

```bash
python -m pip install -r requirements.txt
```

Script tự kết nối thiết bị, kiểm tra quyền root, khởi động lại Google One, chạy `frida-server` khớp phiên bản trên máy tính và đẩy `modules/module_910.apk` lên thiết bị. Khi thoát sẽ tự dọn tiến trình Frida. Không chạy đồng thời nhiều phiên bản hoặc phiên Frida khác.

Việc tra cứu lại đơn hàng đọc trực tiếp từ `library.db` của Play, không phụ thuộc callback Purchase của Frida vốn dễ timeout hoặc xung đột classloader.

## Cách sử dụng

Trên Windows, nhấp đúp:

```text
00_Menu_Chinh_Da_Tai_Khoan.bat
```

hoặc dùng `PlanA_30GB_Gmail_to_Ultra.bat` hay chạy trực tiếp qua dòng lệnh.

Tra cứu chỉ đọc danh sách Offer và gói đăng ký hiện tại:

```bash
python multiline_ultra.py --stage inspect
```

Chạy đủ cả 3 bước:

```bash
python multiline_ultra.py --stage auto
```

Chạy tiếp từ một bước cụ thể:

```bash
python multiline_ultra.py --stage initial
python multiline_ultra.py --stage add-ultra
python multiline_ultra.py --stage strip-base
```

Khi mở qua file `.bat`, chương trình sẽ yêu cầu nhập **bí danh tài khoản hiện tại** (chữ cái, số, dấu gạch dưới hoặc gạch ngang), ví dụ `account-1`, `account-2`. Mỗi bí danh tương ứng với một file trạng thái riêng; đổi tài khoản Google thì dùng bí danh mới, chạy tiếp cho cùng tài khoản thì giữ nguyên bí danh cũ.

Đường dẫn file trạng thái mặc định khi chạy dòng lệnh là `multiline-ultra-report/plan-a-state.json`, có thể chỉ định thủ công:

```bash
python multiline_ultra.py --stage auto --state multiline-ultra-report/account-a.json
```

Nếu trạng thái không khớp giai đoạn mục tiêu, script sẽ dừng trước khi mở hộp thoại thanh toán. Không tự ý ghép token của tài khoản khác hoặc luồng khác.

## Điểm cần đối chiếu ở từng bước

- Bước 1: 30GB, Gmail Add On, số tiền trả hôm nay, từng ưu đãi và tổng giá kỳ sau.
- Bước 2: giữ 30GB, Gmail được thay thế, thời điểm Ultra hiệu lực, tổng hôm nay, ngày trừ tiền gộp đơn đầu tiên và tổng giá kỳ sau.
- Bước 3: 30GB bị gỡ bỏ, cuối cùng chỉ giữ Ultra, tổng hôm nay, giá kỳ sau và ngày hiệu lực.

Sau khi xong Bước 3, trang Đăng ký trên Play có thể vẫn hiển thị gói kết hợp cho chu kỳ hiện tại; hãy xác nhận **số tiền thanh toán lần tới chỉ gồm Ultra**, tức là 30GB sẽ không tự gia hạn sau khi hết hạn.

Giá và ngày hiệu lực luôn lấy theo hộp thoại thanh toán Play thực tế của tài khoản tại thời điểm chạy; script không gán cứng bất kỳ mức giá nào.

## Kiểm tra offline

```bash
python -m unittest discover -s tests -v
python -m py_compile multiline_ultra.py plan_a_device.py plan_a_menu.py plan_a_envcheck.py plan_a_launcher.py
python -m zipfile -t modules/module_910.apk
```
