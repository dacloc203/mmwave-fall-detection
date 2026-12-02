# Xuất APK demo chạy độc lập với Metro

Cập nhật 05/11/2026. Sau thay đổi `329e61d`, bản release mặc định dùng khóa riêng bạn đã cấu hình. Muốn tiếp tục xuất demo bằng `android/app/debug.keystore` có sẵn, thêm cờ **`-PFALLDETECT_DEMO_APK=true`** vào lệnh build bên dưới. Không tự chuyển sang debug key khi thiếu khóa riêng.

Các chức năng MQTT, Firebase/Notifee, đồng bộ lịch sử API, Redux, cài đặt và chủ đề được giữ nguyên. Xem [kiểm tra cấu hình Windows/APK](windows-apk-build.md) để xử lý lỗi Ninja 260 ký tự và lưu thông tin khóa riêng local trước khi pull.

## 1. Pull bản đã hoàn tác

Lưu/commit các thay đổi đang làm trước khi chuyển nhánh. Khi working tree sạch:

```powershell
cd E:\radar
git switch updateApp
git pull --ff-only origin updateApp
```

Nếu bạn đã tạo file khóa riêng, cứ giữ và sao lưu để dùng sau. Bản demo có cờ trên dùng debug keystore; quy tắc Git ignore cho khóa/mật khẩu vẫn được giữ. Thiết lập ký riêng hiện tại đọc `android/keystore.properties`; file `release-signing.properties` từ cấu hình cũ không được dùng.

## 2. Cài dependencies nếu cần

```powershell
cd E:\radar\mobile_app\FallDetectApp
npm ci
```

Máy vẫn cần Node/JDK/Android SDK như khi build app bằng Android Studio. Nếu dependencies đã cài đúng và không thay đổi, bước cài lại không bắt buộc.

## 3. Build APK demo

```powershell
cd E:\radar\mobile_app\FallDetectApp\android
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_DEMO_APK=true" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

- Không cần tạo keystore mới, khai báo mật khẩu hoặc thiết lập GitHub Secrets cho bản này.
- Gradle tự bundle JavaScript/assets vào APK; không cần Metro hay cổng 8082 khi chạy gói này.
- Không cần mở máy ảo để build.
- Hai ABI trên phục vụ điện thoại ARM64 và máy ảo x86_64. Nếu chỉ dùng điện thoại ARM64, có thể đổi thành `-PreactNativeArchitectures=arm64-v8a` để build nhanh hơn và APK nhỏ hơn.
- Máy ARM 32-bit cần ABI phù hợp và dependencies hỗ trợ. Lựa chọn hai ABI trên không có nghĩa cài được trên mọi điện thoại Android.

`assembleRelease` là biến thể đóng gói có JavaScript đi kèm. Với cờ demo, biến thể này được ký bằng debug keystore có sẵn; bỏ cờ demo thì dùng cấu hình khóa riêng.

## 4. Lấy APK

Chờ dòng `BUILD SUCCESSFUL`, sau đó lấy file:

```text
E:\radar\mobile_app\FallDetectApp\android\app\build\outputs\apk\release\app-release.apk
```

Từ thư mục `android`, mở thư mục kết quả:

```powershell
explorer.exe .\app\build\outputs\apk\release
```

Chép APK sang điện thoại, mở file và cho phép ứng dụng quản lý file cài đặt nếu Android yêu cầu. Hoặc cài lên thiết bị ADB đã kết nối:

```powershell
adb install -r .\app\build\outputs\apk\release\app-release.apk
```

`npm run android`/`assembleDebug` thông thường tạo bản phát triển cần Metro; lấy đúng APK trong thư mục `release` cho mục đích demo độc lập.

## 5. Lưu ý khi cài đè

Nếu bản đang cài dùng cùng `debug.keystore` của project và phiên bản phù hợp, có thể cài cập nhật mà không cần gỡ app.

Nếu đã cài APK bằng một khóa riêng khác, Android có thể báo `INSTALL_FAILED_UPDATE_INCOMPATIBLE`. Không dùng `git reset`, force push hay xóa keystore để xử lý lỗi cài đặt. Việc chuyển chữ ký cho cùng application ID thường cần gỡ bản cũ rồi cài lại; gỡ app xóa dữ liệu cục bộ, nên kiểm tra log/cài đặt cần giữ trước khi làm. Dữ liệu server còn tồn tại nhưng API snapshot chỉ tải cửa sổ gần nhất, không bảo đảm khôi phục mọi log local đã mất.

Nếu báo thiếu bộ nhớ cài đặt, kiểm tra dung lượng thiết bị/máy ảo. Build APK và cài APK là hai bước khác nhau; APK có thể đã tạo thành công dù cài đặt thất bại.

## 6. Lỗi đường dẫn CMake trên Windows

Nếu gặp lại `Filename longer than 260 characters`, ưu tiên đường dẫn project ngắn. Có thể thử ánh xạ thư mục app vào một ổ đang trống, ví dụ `R:`:

```powershell
subst R: E:\radar\mobile_app\FallDetectApp
Set-Location R:\android
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_DEMO_APK=true" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Khi đó lấy APK qua `R:\android\app\build\outputs\apk\release`. Giữ đường dẫn build nhất quán. Nếu cache native vẫn chứa đường dẫn cũ, dừng Gradle, xác nhận đúng thư mục và chỉ làm sạch cache sinh ra `.cxx`/`build`; không xóa source hoặc file khóa.

## 7. Phạm vi demo

APK chạy độc lập với máy phát triển nhưng vẫn cần Internet để dùng AWS MQTT/API/FCM. Cài đặt push, quyền Android, kênh âm thanh và âm lượng hệ điều hành vẫn quyết định hiển thị/phát tiếng; đóng gói APK không tự sửa các cài đặt đó.

Khóa debug chỉ dùng cho bản thử nghiệm. Khi chuyển sang phát hành lâu dài, chuẩn bị khóa riêng và kế hoạch chuyển từ bản demo sang bản phát hành. Không tạo lại khóa riêng sau mỗi lần cập nhật.

Môi trường cloud này chưa build APK Android vì thiếu Android SDK. File APK thực tế được tạo trên máy Android Studio của bạn bằng lệnh ở phần 3. Trên Windows, staging native nay dùng root ngắn ngoài project như mô tả trong tài liệu lỗi đường dẫn.
