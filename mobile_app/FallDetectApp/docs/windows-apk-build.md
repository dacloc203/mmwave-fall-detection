# Kiểm tra cấu hình APK và lỗi đường dẫn 260 ký tự trên Windows

Cập nhật 05/11/2026, đối chiếu thay đổi `329e61d` và dòng lỗi người dùng cung cấp.

## 1. Nguyên nhân cụ thể

Lỗi xuất hiện khi Ninja kiểm tra file object của Gesture Handler:

```text
rngesturehandler_codegen_autolinked_build/CMakeFiles/react_codegen_rngesturehandler_codegen.dir/E_/radar/mobile_app/FallDetectApp/node_modules/react-native-gesture-handler/shared/shadowNodes/react/renderer/components/rngesturehandler_codegen/RNGestureHandlerDetectorShadowNode.cpp.o
```

Chỉ phần đường dẫn tương đối này đã có **282 ký tự**, chưa cộng thư mục build CMake. Đây là giới hạn đường dẫn mà công cụ native gặp trên Windows, không phải quy định tên repo, tên APK hoặc `applicationId` chỉ được dài tối đa 260 ký tự.

Cấu trúc đường dẫn gồm thư mục staging `.cxx`, build type/ABI, tên target codegen, tên source đã mã hóa đường dẫn tuyệt đối và đuôi `.o`. Tên target dài cộng với staging nằm sâu trong project có thể khiến CMake không rút gọn đủ, dù thư mục gốc đã là `E:\radar`.

Không đổi `com.falldetectapp`, tên Firebase app hay topic MQTT để xử lý lỗi này. Bật Windows Long Paths cũng không bảo đảm mọi phiên bản CMake/Ninja/NDK đang dùng đều bỏ giới hạn cũ.

## 2. Cách đã sửa trong code

Chỉ trên Windows:

- CMake staging của module app chuyển ra thư mục ngắn mặc định **`E:\fd-cxx\app-<12-ký-tự-hash>`** nếu project nằm trên ổ E. Trên ổ khác dùng thư mục `fd-cxx` của ổ đó.
- Hash được tạo từ đường dẫn project để các bản checkout không dùng chung cache native.
- Truyền `-DCMAKE_OBJECT_PATH_MAX=240` để CMake rút gọn phần tên object khi cần, chừa khoảng trống dưới giới hạn 260.
- Có thể đổi root cache bằng `FALLDETECT_CXX_ROOT` trong Gradle properties hoặc biến môi trường, ví dụ `E:/cxx`.

Phải làm ngắn staging **cùng với** cấu hình object path. Chỉ đặt `CMAKE_OBJECT_PATH_MAX=128` khi thư mục target đã quá sâu có thể không giúp: CMake không thể hash để làm ngắn chính phần thư mục target cố định.

Các thay đổi này không di chuyển repo, không đổi đường dẫn API, MQTT, ID ứng dụng, SDK/NDK hoặc thư viện. Trên Linux/macOS giữ staging mặc định.

## 3. Nhận xét cấu hình ký APK bạn vừa thay đổi

| Thay đổi | Đánh giá |
| --- | --- |
| Thêm `signingConfigs.release` | Đúng hướng nếu muốn dùng file khóa riêng đã tạo |
| `buildTypes.release` trỏ `signingConfigs.release` | Đúng cho bản ký riêng; không phải nguyên nhân lỗi CMake |
| `MYAPP_UPLOAD_STORE_FILE=my-upload-key.keystore` | Với `file(...)` ở module app, file được tìm trong `android/app`; file này cần có trên máy bạn |
| Alias `my-key-alias` | Chỉ đúng nếu khớp alias thật trong keystore; không thể xác minh chỉ từ source |
| Hai mật khẩu trong `android/gradle.properties` | Đã bị commit theo Git; chuyển sang file local để không tiếp tục đưa giá trị vào commit mới |
| SDK 37, Build Tools 37.0.0, NDK 27.1.12297006 | Giữ cấu hình hiện có; chưa có căn cứ quy lỗi 260 ký tự cho các giá trị này |
| `newArchEnabled=true`, Hermes | Giữ nguyên, không tắt kiến trúc React Native để né lỗi đường dẫn |
| `versionCode=1`, `versionName=1.0` | Hợp lệ cho bản đầu; tăng versionCode khi phân phối bản cập nhật cần cài đè |

File `.keystore` không có trong repository đang kiểm tra và đang được Git ignore. Vì vậy chưa thể xác nhận mật khẩu/alias hoặc certificate khớp file trên máy bạn. Không gửi file khóa hoặc mật khẩu lên chat để kiểm tra.

Mật khẩu đã có trong commit cũ vẫn còn trong lịch sử Git; bỏ khỏi bản mới không tự xóa lịch sử. Giữ và sao lưu đúng keystore đã tạo. Không tạo một khóa khác chỉ để xử lý lỗi đường dẫn vì nó thay đổi chữ ký ứng dụng.

## 4. Trước khi pull: lưu thông tin ký trên máy

Nếu bốn dòng `MYAPP_UPLOAD_*` hiện vẫn nằm trong `android/gradle.properties`, chạy khối sau trên **máy Windows của bạn trước khi pull**, để lưu chúng vào file local mà không in giá trị ra màn hình:

```powershell
cd E:\radar\mobile_app\FallDetectApp\android
$localSigningPath = Join-Path (Get-Location).Path 'keystore.properties'
if (!(Test-Path -LiteralPath $localSigningPath)) {
    $localSigningLines = @(Get-Content .\gradle.properties | Where-Object { $_ -match '^MYAPP_UPLOAD_' })
    if ($localSigningLines.Count -gt 0) {
        [IO.File]::WriteAllLines($localSigningPath, [string[]]$localSigningLines, [Text.UTF8Encoding]::new($false))
    }
}
```

File local có dạng dưới đây; **các mật khẩu trong ví dụ là chỗ thay thế**, không phải giá trị cần dùng:

```properties
MYAPP_UPLOAD_STORE_FILE=my-upload-key.keystore
MYAPP_UPLOAD_KEY_ALIAS=my-key-alias
MYAPP_UPLOAD_STORE_PASSWORD=MAT_KHAU_KEYSTORE_CUA_BAN
MYAPP_UPLOAD_KEY_PASSWORD=MAT_KHAU_PRIVATE_KEY_CUA_BAN
```

Nếu đã pull và các dòng không còn trong `gradle.properties`, mở/tạo `android/keystore.properties` bằng VS Code và điền lại thông tin bạn đã dùng khi tạo khóa. Không ghi đè một file local đang dùng đúng. File này được Git ignore; không `git add -f` file mật khẩu/keystore.

File local ưu tiên theo project. Nếu không có giá trị local, code vẫn hỗ trợ cùng tên biến trong Gradle user properties hoặc môi trường để tương thích thiết lập workstation/CI có sẵn.

## 5. Pull và tạo lại cache CMake

Khi đã lưu thay đổi đang làm và thông tin ký local:

```powershell
cd E:\radar
git switch updateApp
git pull --ff-only origin updateApp
cd mobile_app\FallDetectApp\android
.\gradlew.bat --stop
```

Ở đúng thư mục `android`, có thể xóa **chỉ cache native cũ**:

```powershell
if (Test-Path .\app\.cxx) { Remove-Item -LiteralPath .\app\.cxx -Recurse -Force }
if (Test-Path .\.cxx) { Remove-Item -LiteralPath .\.cxx -Recurse -Force }
```

Không xóa source, `node_modules`, file keystore hoặc dữ liệu ứng dụng. Sau thay đổi này, staging mới nằm ngoài project; cache `.cxx` cũ không còn là vị trí dùng cho module app.

## 6. Build bằng đúng khóa bạn đã cấu hình

```powershell
.\gradlew.bat :app:validateApkSigning
.\gradlew.bat :app:assembleRelease "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Lệnh mặc định giữ cách ký release riêng của bạn. `validateApkSigning` kiểm tra đủ thông tin và file khóa tồn tại; Android Gradle Plugin tiếp tục kiểm tra mật khẩu/alias khi ký thật.

Muốn xác nhận alias bằng keytool mà không đặt mật khẩu vào lệnh:

```powershell
keytool -list -v -keystore .\app\my-upload-key.keystore -alias my-key-alias
```

Nhập mật khẩu theo lời nhắc. Lệnh này đọc keystore hiện có, không tạo lại khóa.

Nếu cần **APK demo dùng debug key có sẵn**, chỉ định rõ:

```powershell
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_DEMO_APK=true" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Không có chế độ tự động ký debug khi thiếu cấu hình khóa riêng. Chỉ dùng debug key khi chủ động thêm cờ demo; hai kiểu chữ ký khác nhau có thể không cài đè lên nhau.

APK vẫn nằm tại:

```text
E:\radar\mobile_app\FallDetectApp\android\app\build\outputs\apk\release\app-release.apk
```

Chỉ staging CMake được làm ngắn; không phải chuyển sang lấy APK trong `E:\fd-cxx`. Các ABI nêu trên dành cho điện thoại ARM64 và emulator x86_64, không thay cho kiểm tra kiến trúc thiết bị thực tế.

## 7. Nếu ổ gốc không cho tạo thư mục cache

Dùng một đường dẫn cache ngắn trên ổ bạn có quyền ghi, ví dụ:

```powershell
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_CXX_ROOT=E:/cxx" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Có thể thêm cùng thuộc tính vào `%USERPROFILE%\.gradle\gradle.properties` để tiếp tục dùng lệnh `assembleRelease` thông thường. Tránh đặt root cache mới vào một thư mục dài hoặc chính `android/app/build`. Nếu báo lỗi quyền ghi thì xử lý đường dẫn cache, không tạo lại khóa ký.

## 8. Kiểm chứng và giới hạn

Đã đối chiếu cách CMake 3.22.1 rút gọn tên object và kiểm tra đường dẫn mẫu từ lỗi thực tế. Bài thử target có tên như Gesture Handler tạo đường dẫn 483 ký tự khi staging sâu; staging ngắn cùng giới hạn 240 tạo đường dẫn đã hash dài 234 ký tự và được Ninja biên dịch thành công. Bài thử chỉ đặt 128 vẫn không đủ khi thư mục target quá sâu.

Đã chạy 13 kiểm tra Gradle fixture về cú pháp, nhánh staging Windows/Linux, đường dẫn override, chọn demo rõ ràng, cấu hình ký local/Gradle/environment, file khóa thiếu và đọc UTF-8 BOM. Chúng không xác nhận mật khẩu/private key thật vì chỉ kiểm tra cấu hình mẫu và sự tồn tại file.

Các kiểm tra cấu hình/fixture không phải một lần build APK trên Windows. Môi trường cloud không có Android SDK/Windows hoặc private keystore của bạn để xác nhận APK cuối.

Nếu còn lỗi sau khi pull, cần xem đường dẫn mới trong dòng `ninja: error`: staging của module app phải chuyển sang root ngắn, tên source dài có thể được thay bằng hash. Nếu vẫn thấy staging `.cxx` cũ, kiểm tra đang build đúng checkout/nhánh và Android Studio có đang dùng cache/đường dẫn project khác không.
