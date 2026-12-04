# Hướng dẫn sử dụng Plan A (30GB + Gmail -> AI Ultra)

Tài liệu này mô tả toàn bộ các file `.bat` và `.py` trong thư mục `Google_AI_Ultra`. Tất cả các file `.bat` chỉ cần nhấp đúp để chạy, script sẽ tự xin quyền Administrator (nhấn «Yes» trên hộp thoại UAC), không cần mở CMD thủ công.

---

## 0. Lưu ý nhanh và trạng thái tham chiếu ban đầu

Bảng dưới đây là cấu hình và kết quả kiểm tra thực tế được ghi nhận khi bàn giao bộ công cụ gốc trên môi trường mẫu (Windows + MuMu `x86_64` + `Python` + `frida 16.5.9`):

| Hạng mục | Trạng thái ghi nhận | Ghi chú |
| --- | --- | --- |
| Python | Đạt (3.9+) | Bản gốc ghi nhận `3.14.6` (`E:\anaconda\python.exe`) |
| frida (trên máy tính) | Đạt (16.x) | Bản gốc `16.5.9` (bắt buộc đúng dòng `16.x` theo `requirements.txt`) |
| adb | Đạt | Dùng `platform-tools\adb.exe` hoặc adb của giả lập, lưu vào `_env.local.bat` |
| Kết nối giả lập | Đạt | Ví dụ `127.0.0.1:16384` (MuMu) / `emulator-5554` |
| ROOT | Đã bật | `uid=0(root)` |
| ABI thiết bị | `x86_64` | `frida-server` tải đúng kiến trúc tương ứng với thiết bị |
| Play Store | Đã cài | `com.android.vending` |
| Google One | Đã cài | `com.google.android.apps.subscriptions.red` |
| Module Billing cục bộ | Nguyên vẹn | `modules/module_910.apk` (187.862 byte) |
| Unit test offline | Đạt 10/10 | Kiểm tra logic cốt lõi không cần thiết bị |
| Luồng đầu cuối | Đã thông | Tiêm Frida -> nạp Billing 9.1.0 -> đọc Offer -> mở hộp thoại thanh toán |

Ví dụ danh sách Offer đọc thực tế từ bước `02`:

```text
g1.30gb             | US$0.89/P1M
g1.workspace_addon  | US$20.00/P1Y
g1.workspace_addon  | eft-12m | Miễn phí/P1Y -> US$2.00/P1M
g1.workspace_addon  | eft-1m  | Miễn phí/P1M -> US$2.00/P1M
g1.workspace_addon  | US$2.00/P1M
g1.ai.pro           | US$199.99/P1M
```

> Giá hiển thị thực tế luôn phụ thuộc vào tài khoản và khu vực trên hộp thoại thanh toán Play tại thời điểm bạn chạy; danh sách trên chỉ là ảnh chụp tham khảo.

### Về «bí danh» (alias)

Bí danh **không phải địa chỉ Gmail hay mật khẩu**, mà chỉ là một **tên mã ngắn** do bạn tự đặt cho tài khoản đó, mục đích duy nhất là tách riêng file trạng thái giữa các tài khoản:

- Đường dẫn file trạng thái: `multiline-ultra-report\<bi-danh>.json`.
- Bước 1 dùng `acc1` thì Bước 2 và Bước 3 bắt buộc vẫn dùng `acc1` (nếu không sẽ không tìm thấy `purchaseToken` của bước trước và script sẽ chặn lại).
- Khi đổi sang tài khoản Google thứ hai thì dùng bí danh mới, ví dụ `acc2`, hai bên hoàn toàn độc lập.
- Chỉ dùng chữ cái, số, dấu gạch dưới (`_`), dấu gạch ngang (`-`); nhấn Enter luôn để dùng mặc định `acc1`.

### Các điểm thiết kế đã được chuẩn hoá

1. Tự tải và đẩy `frida-server` đúng ABI thiết bị lên `/data/local/tmp/frida-server-<version>`.
2. File `01` tự ghi lại đường dẫn `adb.exe` khả dụng vào `_env.local.bat` để các file `.bat` khác dùng lại.
3. Tự tạo thư mục lưu trạng thái `multiline-ultra-report\`.
4. **Toàn bộ nội dung bên trong file `.bat` đều thuần ASCII**, toàn bộ thông báo tiếng Việt có dấu được đặt trong `plan_a_launcher.py` và các module Python.
   Lý do: `cmd.exe` khi chạy dưới `chcp 65001` đọc file `.bat` theo từng khối byte; nếu để chuỗi đa byte dài trong `.bat` rất dễ bị cắt ngang và biến nửa câu thành lệnh thực thi gây lỗi. Để chữ tiếng Việt có dấu trong Python giúp hiển thị UTF-8 ổn định, không vỡ font.
5. Bước `99` dọn dẹp chạy hoàn toàn bằng Python thay cho lệnh `for /f` lồng ngoặc kép gọi `adb`.
6. Mỗi file `.bat` đều có `setlocal` và truyền lại mã thoát (`exit /b %RC%`) kèm `pause` để không bị tắt ngang cửa sổ khi lỗi.

---

## 1. Danh sách file: Khi nào dùng file nào

| File | Chức năng | Khi nào chạy |
| --- | --- | --- |
| `00_Menu_Chinh_Da_Tai_Khoan.bat` | Menu chọn chức năng: 1 Xem / 2 Tự động 3 bước / 3-5 Chạy từng bước, hỏi bí danh trước | Khi muốn chọn mọi bước trong 1 cửa sổ |
| **`01_Kiem_Tra_Va_Sua_Moi_Truong.bat`** | Kiểm tra Python, frida, adb, thiết bị, ROOT, Play, Google One, module; tự sửa được sẽ xử lý luôn (cài frida 16.x, lưu `ADB_PATH`, tải trước `frida-server`, tạo thư mục trạng thái) | **Lần đầu sử dụng, khi đổi máy, sau khi cài Python/frida, hoặc khi cần sửa lỗi môi trường** |
| `02_Tra_Cuu_Chi_Doc_Offer_Va_Goi.bat` | Chỉ đọc: liệt kê Offer của `g1.30gb` / `g1.workspace_addon` / `g1.ai.pro` và gói đang đăng ký | Sau khi đổi tài khoản để chắc chắn đọc được Offer; hoặc kiểm tra lại sau khi mua |
| `03_Chay_Du_3_Buoc_Tu_Dong.bat` | Chạy liền mạch `initial` -> `add-ultra` -> `strip-base` | Khi tài khoản sạch (chưa có gói Google One nào) và muốn đi hết 3 bước liên tiếp |
| `04_Buoc_1_30GB_Va_Gmail.bat` | Chỉ chạy Bước 1: 30GB + Gmail Add On | Đơn đầu tiên trên tài khoản mới |
| `05_Buoc_2_Doi_Sang_Ultra.bat` | Chỉ chạy Bước 2: giữ 30GB, đổi Gmail sang Ultra (`WITHOUT_PRORATION` cấp Item) | Sau khi bước 04 đã tra cứu thành công và muốn chạy riêng Bước 2 |
| `06_Buoc_3_Bo_30GB_Chi_Giu_Ultra.bat` | Chỉ chạy Bước 3: gỡ 30GB, chỉ giữ Ultra | Sau khi bước 05 đã tra cứu thành công |
| `07_Tu_Kiem_Tra_Offline_UnitTest.bat` | Không chạm vào điện thoại: chạy unit test + biên dịch cú pháp + kiểm tra file APK | Khi đổi máy, vừa sửa file `.py` hoặc nghi ngờ file tải bị lỗi |
| `09_Mo_Huong_Dan_Su_Dung.bat` | Mở file hướng dẫn này bằng trình xem mặc định | Khi cần tra cứu nhanh |
| `99_Don_Dep_Dung_Frida.bat` | Dừng tiến trình frida trên thiết bị, xoá `library.db` tạm, dọn `__pycache__` (không xoá file trạng thái) | Khi lần chạy trước bị tắt ngang, báo lỗi khởi động `frida-server`, hoặc muốn làm sạch lại |
| `PlanA_30GB_Gmail_to_Ultra.bat` | File mở menu tương đương `00` | Khi quen dùng tên file gốc |
| `_common.bat` | Khởi tạo môi trường dùng chung (tìm Python/adb, đặt UTF-8, tạo thư mục) | **Không nhấp đúp trực tiếp**, do các file `.bat` khác gọi |
| `plan_a_launcher.py` | Giao diện tiếng Việt: banner, hỏi bí danh, giải thích kết quả, điều phối các bước | Không nhấp đúp trực tiếp, được `.bat` gọi qua `--stage` |

> Khác biệt cốt lõi của 3 bước (đã cố định trong script, không cần nhập tham số):
> - Bước 1: `g1.30gb` + `g1.workspace_addon`
> - Bước 2: giữ `g1.30gb`, dùng `g1.ai.pro` thay thế `g1.workspace_addon`
> - Bước 3: chỉ gửi `g1.ai.pro` (gói 30GB cũ bị gỡ theo `WITHOUT_PRORATION`)

---

## 2. Quy trình chuẩn (làm đúng thứ tự)

### Lần đầu dùng / Máy mới

1. `01_Kiem_Tra_Va_Sua_Moi_Truong.bat` -> phải thấy dòng «Môi trường đã sẵn sàng»
2. `02_Tra_Cuu_Chi_Doc_Offer_Va_Goi.bat` -> thấy danh sách Offer và trạng thái gói đăng ký
3. `04` -> `05` -> `06` (hoặc chạy thẳng `03`)

### Đổi sang tài khoản Google khác

- Đổi tài khoản và đăng nhập Play Store trên giả lập;
- Chạy lại `01` một lần (kiểm tra Google One mở được với tài khoản đó);
- Chạy `02` để xác nhận Offer;
- Chạy `04`/`05`/`06` với **bí danh mới** (ví dụ `account-2`). Bí danh khác = file trạng thái khác, không đè lên nhau.

### Bị ngắt giữa chừng / Mới mua 1-2 bước

- Xem trong `multiline-ultra-report\` đã có bí danh nào;
- Dùng **đúng bí danh đó** chạy tiếp bước tương ứng: Bước 2 dùng `05`, Bước 3 dùng `06`;
- Nếu trạng thái không khớp, script sẽ dừng **trước khi** mở hộp thoại thanh toán, không đặt nhầm đơn.

### Thứ tự xử lý khi gặp lỗi

1. `99_Don_Dep_Dung_Frida.bat` (dọn tiến trình frida còn sót)
2. `01_Kiem_Tra_Va_Sua_Moi_Truong.bat` (xem mục nào bị `[X]`)
3. `07_Tu_Kiem_Tra_Offline_UnitTest.bat` (loại trừ lỗi hỏng code/file APK)
4. Chạy lại `02` để kiểm tra thông luồng

---

## 3. Những gì cần tự đối chiếu ở từng bước

Script **chỉ mở hộp thoại thanh toán Play, không bao giờ tự bấm đăng ký**. Bạn tự kiểm tra thông tin trên màn hình thanh toán, mua xong rồi mới quay lại cửa sổ dòng lệnh nhập `y` để script đọc `library.db` của Play và xác nhận đơn mới; nhập bất kỳ ký tự nào khác đều sẽ dừng lại.

- **Bước 1**: số tiền trả hôm nay, ưu đãi và tổng giá kỳ sau của 30GB và Gmail Add On.
- **Bước 2**: 30GB vẫn được giữ lại, Gmail bị thay thế, thời điểm Ultra hiệu lực, tổng hôm nay, ngày trừ tiền gộp đơn đầu tiên và tổng giá kỳ sau.
- **Bước 3**: 30GB bị gỡ bỏ, tổng hôm nay, giá kỳ sau và ngày hiệu lực.
- **Kết thúc**: vào trang Đăng ký trên Play xác nhận **số tiền thanh toán lần tới chỉ gồm Ultra**. Chu kỳ hiện tại có thể vẫn hiển thị gói kết hợp, miễn là xác nhận 30GB không gia hạn sau khi hết hạn.

Giá và ngày hiệu lực luôn lấy theo hộp thoại thanh toán thực tế của tài khoản tại thời điểm mua; script không gán cứng giá tiền.

---

## 4. Cơ chế quyền Admin và tự động sửa môi trường của `.bat`

- **Tự xin quyền Admin**: mỗi file `.bat` đều kiểm tra `fltmc` ở đầu file; nếu chưa có quyền quản trị sẽ tự gọi lại chính nó bằng `Start-Process -Verb RunAs` (bấm «Yes» trên UAC).
- **File `.bat` chỉ làm 3 việc**: nâng quyền, gọi `plan_a_launcher.py`, `pause`. Nội dung thuần ASCII để tránh lỗi `cmd.exe` cắt chuỗi khi đọc UTF-8.
- **Tiếng Việt do Python xuất**: `plan_a_launcher.py` xuất toàn bộ menu, lời nhắc và giải thích; `_common.bat` đặt `chcp 65001`, `PYTHONUTF8=1` và `PYTHONIOENCODING=utf-8` để hiển thị chuẩn.
- **Tự tìm Python**: quét theo thứ tự `.venv` -> `python.exe` trong `PATH` -> `E:\anaconda` -> `E:\Python` -> `%LOCALAPPDATA%\Programs\Python\3.1x` -> `C:\Python31x`; nếu chưa có thì `01` thử cài qua `winget install Python.Python.3.12`.
- **Tự tìm adb**: lưu vào `_env.local.bat` (do `01` tạo) để các file `.bat` khác dùng lại; hỗ trợ Android SDK platform-tools, MuMu, LDPlayer, Nox.
- **Tự khớp phiên bản frida**: yêu cầu dòng `16.x` (`frida-server` trên thiết bị phải trùng tuyệt đối với máy tính). Nếu thiếu hoặc lệch phiên bản, `01` tự chạy `pip install "frida>=16,<17"` (có fallback mirror).
- **Thiết bị chưa kết nối**: `01` tự thử `adb connect` tới các cổng giả lập phổ biến (`16384`, `7555`, `16416`, `62001`, `21503`, `5555`).
- **Tải trước frida-server**: `01` tự lấy đúng ABI thiết bị từ GitHub (`frida-server-<version>-android-<arch>.xz`) và đẩy vào `/data/local/tmp/`. Thư mục `.runtime\` dùng làm bộ đệm tạm khi tải.
- **Thư mục trạng thái**: tự tạo `multiline-ultra-report\`, mỗi bí danh tương ứng 1 file `<bi-danh>.json`.

---

## 5. Bảng xử lý lỗi thường gặp

| Thông báo lỗi | Nguyên nhân | Cách xử lý |
| --- | --- | --- |
| `'...' is not recognized as an internal or external command` | Đang chạy bản `.bat` cũ có chứa ký tự không phải ASCII | Đã xử lý triệt để bằng cách giữ `.bat` thuần ASCII; hãy dùng đúng các file `.bat` hiện tại trong thư mục |
| `Khởi chạy tiến trình Google One thất bại` | Thiết bị chưa cài Google One | Cài «Google One» từ Play Store trên giả lập và đăng nhập tài khoản |
| `Không phát hiện thiết bị` | MuMu chưa bật / chưa mở ADB debugging | Khởi động MuMu -> bật ADB debugging trong cài đặt -> chạy `01` |
| `Thiết bị chưa có quyền root` | Chưa bật ROOT trên MuMu | Cài đặt MuMu -> Khác -> bật ROOT -> khởi động lại giả lập -> chạy `01` |
| `Khởi động frida-server thất bại` | Lệch phiên bản, kẹt cổng hoặc bị antivirus chặn | Chạy `99` để dọn -> chạy `01` để đồng bộ lại phiên bản -> chạy lại |
| `Hết thời gian chờ sự kiện Frida: ready` | Google One bị tắt hoặc Play Services lỗi | Mở thủ công Google One và Play Store một lần rồi chạy lại `02` |
| `Cài đặt thất bại` / không nối được PyPI | Lỗi mạng | `01` tự thử mirror dự phòng; nếu vẫn lỗi hãy bật proxy rồi chạy lại |
| `Trạng thái không khớp với add-ultra` | Nhập sai bí danh hoặc chưa hoàn thành Bước 1 | Nhập **đúng y hệt** bí danh của Bước 1; nếu cần thì chạy lại từ `04` |
| `Không tra cứu thấy đơn hàng mới khớp hoàn toàn với gói ở giai đoạn này` | Chưa thanh toán xong trên Play / việc gỡ 30GB chờ hết chu kỳ mới hiệu lực | Kiểm tra trang Đăng ký trên Play; với Bước 3 có thể đợi tới lúc hiệu lực rồi chạy lại `06` |
| `Mã thoát 2` | Bạn không nhập `y` mà chủ động dừng ở bước xác nhận | Phần đã mua trước đó đã được lưu, có thể dùng `05`/`06` để chạy tiếp |
| Hiển thị dấu hỏi hoặc ô vuông trong terminal | Chạy `python` trực tiếp trong terminal cũ không hỗ trợ UTF-8 | Chạy qua các file `.bat` trong thư mục này (đã cấu hình `chcp 65001` và biến UTF-8) |

---

## 6. Lệnh tương đương khi chạy thủ công (dành cho debug)

Trước tiên `cd /d` vào thư mục này, sau đó:

```bat
:: Khuyên dùng: chạy qua giao diện tiếng Việt (tương đương nhấp đúp .bat)
python plan_a_launcher.py --stage inspect
python plan_a_launcher.py --stage auto
python plan_a_launcher.py --stage initial
python plan_a_launcher.py --stage add-ultra
python plan_a_launcher.py --stage strip-base
python plan_a_launcher.py --stage envcheck
python plan_a_launcher.py --stage selftest
python plan_a_launcher.py --stage cleanup

:: Gọi thẳng script lõi (tự truyền đường dẫn file trạng thái)
python multiline_ultra.py --stage inspect
python multiline_ultra.py --stage auto       --state multiline-ultra-report\acc1.json
python multiline_ultra.py --stage initial    --state multiline-ultra-report\acc1.json
python multiline_ultra.py --stage add-ultra  --state multiline-ultra-report\acc1.json
python multiline_ultra.py --stage strip-base --state multiline-ultra-report\acc1.json

:: Kiểm tra / tự sửa môi trường / đẩy trước frida-server
python plan_a_envcheck.py --fix --prefetch-frida-server
```

File trạng thái mặc định là `multiline-ultra-report\plan-a-state.json`; đổi bí danh đồng nghĩa với đổi file trạng thái.
**Không tự ý ghép token của các tài khoản hoặc quy trình khác nhau.**

---

## 7. Ba nguyên tắc cần nhớ

1. Một bí danh = một tài khoản = một chuỗi trạng thái; `04`/`05`/`06` phải dùng cùng một bí danh.
2. Script không bao giờ tự bấm đăng ký thay bạn; mỗi bước đều phải tự đối chiếu số tiền và ngày hiệu lực trên hộp thoại thanh toán.
3. Sau khi xong bước cuối, hãy vào trang Đăng ký trên Play xác nhận «lần thanh toán tiếp theo chỉ gồm Ultra» và 30GB không tự gia hạn nữa.
