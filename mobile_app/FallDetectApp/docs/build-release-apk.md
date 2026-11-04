# Xuất APK release bằng khóa riêng

Cập nhật 04/11/2026. Hướng dẫn dành cho ứng dụng React Native trong `mobile_app/FallDetectApp`, người dùng Windows/PowerShell và Android Studio. APK release chứa JavaScript trong gói cài, chạy độc lập với Metro; vẫn cần Internet cho MQTT/API/FCM.

## 1. Cấu hình đã được chuẩn bị

- Bản `debug` tiếp tục dùng `debug.keystore` để phát triển.
- Bản `release` yêu cầu keystore riêng, không tự quay về khóa debug khi thiếu cấu hình.
- Kiểm tra file khóa, alias, mật khẩu và hạn certificate trước khi build release.
- Đọc cấu hình từ `android/release-signing.properties` chỉ có trên máy bạn, hoặc các biến môi trường `FALLDETECT_RELEASE_*` cho CI.
- File mật khẩu và các đuôi khóa riêng `.p12`, `.jks`, `.pfx`, `.keystore` được Git ignore trong thư mục app, ngoại trừ debug keystore đã có.
- Có workflow GitHub Actions chạy thủ công, build APK ký riêng và lưu trong **Artifacts**. Không tự chạy khi push/PR và không tự phát hành lên Google Play.

File APK là kết quả build, **không được commit vào Git**. `git pull` tải source/cấu hình; APK được lấy từ máy build hoặc tải riêng ở Artifacts.

## 2. Pull cấu hình mới về máy

Lưu/commit các thay đổi đang làm trên máy trước khi chuyển nhánh. Khi working tree sạch:

```powershell
cd E:\radar
git switch updateApp
git pull --ff-only origin updateApp
cd mobile_app\FallDetectApp
npm ci
```

Nếu bạn đã merge vào `main` và muốn build nhánh đó, thay hai chỗ `updateApp` bằng `main` sau khi xác nhận `main` có các thay đổi ký release. Không dùng force pull hoặc xóa project để xử lý một lần pull thất bại.

Máy cần Node.js 22.11 trở lên trong dòng 22 hoặc phiên bản phù hợp với dependencies, JDK 17/21 tương thích Gradle và Android SDK. Cấu hình hiện dùng compile SDK **37**, Build Tools **37.0.0**, NDK **27.1.12297006**. Kiểm tra trong SDK Manager của Android Studio nếu Gradle báo thiếu thành phần. Các lệnh build không yêu cầu mở máy ảo.

## 3. Tạo khóa phát hành — chỉ làm lần đầu

**Nếu bạn đã phát hành app bằng một khóa riêng, dùng lại chính khóa đó**, không tạo một khóa khác để cập nhật app đã cài. Các bước sau dành cho khóa riêng đầu tiên.

Tạo thư mục ngoài repo:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.android\keystores" | Out-Null
```

Chạy keytool; mật khẩu được nhập tương tác, không đưa trực tiếp vào lệnh:

```powershell
keytool -genkeypair -v -storetype PKCS12 -keystore "$env:USERPROFILE\.android\keystores\falldetect-release.p12" -alias falldetect -keyalg RSA -keysize 2048 -validity 10000
```

Điền mật khẩu và thông tin chủ sở hữu theo lời nhắc. Với PKCS12 của hướng dẫn này, dùng cùng mật khẩu cho keystore và private key. Nếu file đã tồn tại, không ghi đè hoặc xóa; xác định đó có phải khóa cần tiếp tục sử dụng không.

Nếu PowerShell không tìm thấy `keytool`, dùng công cụ đi kèm JDK/Android Studio. Ví dụ đường dẫn thường gặp:

```powershell
& "C:\Program Files\Android\Android Studio\jbr\bin\keytool.exe" -genkeypair -v -storetype PKCS12 -keystore "$env:USERPROFILE\.android\keystores\falldetect-release.p12" -alias falldetect -keyalg RSA -keysize 2048 -validity 10000
```

Đây là cách thay thế cho lệnh trên, không phải tạo thêm một khóa lần thứ hai.

Giữ bản sao an toàn của file `.p12`, mật khẩu và alias ở nơi độc lập với máy hiện tại. Không đưa file khóa vào Git hoặc gửi qua chat. Cập nhật APK trực tiếp về sau cần tiếp tục ký bằng đúng khóa; Android không coi hai khóa khác nhau là cùng người phát hành.

## 4. Khai báo khóa trên máy

Từ thư mục `FallDetectApp`:

```powershell
Copy-Item android\release-signing.properties.example android\release-signing.properties
code android\release-signing.properties
```

Chỉ copy mẫu lần đầu. Nếu đã có file cấu hình, mở và kiểm tra file hiện tại thay vì ghi đè.

Điền nội dung tương ứng với khóa của bạn:

```properties
storeFile=C:/Users/TEN_USER_WINDOWS/.android/keystores/falldetect-release.p12
storeType=PKCS12
storePassword=MAT_KHAU_BAN_DA_TAO
keyAlias=falldetect
keyPassword=MAT_KHAU_BAN_DA_TAO
```

Thay đường dẫn và các giá trị mẫu bằng dữ liệu của bạn. Trong file Java properties, dùng dấu `/` cho đường dẫn Windows và không thêm dấu nháy quanh giá trị. Ký tự `\` trong mật khẩu phải escape thành `\\` theo cú pháp Java properties. Nếu dùng khóa JKS cũ, điền đúng `storeType=JKS`, alias và hai mật khẩu hiện có.

Kiểm tra file mật khẩu đang được bỏ qua bởi Git:

```powershell
git check-ignore android/release-signing.properties
```

Kết quả cần có tên file đó. Không dùng `git add -f` cho khóa hoặc file mật khẩu.

Biến môi trường nếu có sẽ được ưu tiên hơn file local:

| Biến | Trường trong file local |
| --- | --- |
| `FALLDETECT_RELEASE_STORE_FILE` | `storeFile` |
| `FALLDETECT_RELEASE_STORE_TYPE` | `storeType`, mặc định `PKCS12` |
| `FALLDETECT_RELEASE_STORE_PASSWORD` | `storePassword` |
| `FALLDETECT_RELEASE_KEY_ALIAS` | `keyAlias` |
| `FALLDETECT_RELEASE_KEY_PASSWORD` | `keyPassword` |

## 5. Kiểm tra khóa rồi build APK trên Windows

```powershell
cd E:\radar\mobile_app\FallDetectApp\android
.\gradlew.bat :app:validateFallDetectReleaseSigning
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_VERSION_CODE=1" "-PFALLDETECT_VERSION_NAME=1.0.0" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

`arm64-v8a,x86_64` tạo một APK chứa hai kiến trúc: điện thoại ARM64 và máy ảo x86_64. Nếu chỉ cài trên điện thoại ARM64, dùng `-PreactNativeArchitectures=arm64-v8a` để giảm thời gian build và kích thước. Máy ARM 32-bit cần ABI tương ứng và dependencies hỗ trợ; đừng mặc định mọi điện thoại đều dùng ARM64.

Lệnh Gradle release tự bundle JavaScript/assets; không cần mở Metro, không dùng `npm run android` để xuất APK phát hành và không tạo bundle thủ công trong `src/main/assets`.

Lần đầu có thể mất nhiều thời gian vì tải dependencies và biên dịch native. Các warning deprecated không nhất thiết làm build thất bại; xem dòng task lỗi và nguyên nhân thực tế nếu không có `BUILD SUCCESSFUL`.

APK sau khi thành công:

```text
E:\radar\mobile_app\FallDetectApp\android\app\build\outputs\apk\release\app-release.apk
```

Mở thư mục kết quả từ thư mục `android`:

```powershell
explorer.exe .\app\build\outputs\apk\release
```

File này có chữ ký riêng, có thể chép sang điện thoại hoặc cài bằng ADB nếu chữ ký khớp với bản đã cài:

```powershell
adb install -r .\app\build\outputs\apk\release\app-release.apk
```

Kiểm tra signature nếu Build Tools nằm ở vị trí SDK mặc định:

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\build-tools\37.0.0\apksigner.bat" verify --verbose --print-certs .\app\build\outputs\apk\release\app-release.apk
```

Nếu SDK ở nơi khác, thay đường dẫn theo SDK Manager.

## 6. Bản đang cài và các lần cập nhật sau

App hiện dùng `applicationId=com.falldetectapp`. Một APK ký bằng khóa riêng mới **không cài đè được** bản cùng application ID đang ký bằng debug key. Lỗi thường gặp là `INSTALL_FAILED_UPDATE_INCOMPATIBLE`.

Muốn chuyển từ bản debug sang khóa riêng cho cùng application ID thường cần gỡ bản debug rồi cài bản mới. Gỡ app xóa log/cache/cài đặt/tombstone trên điện thoại, nên kiểm tra dữ liệu cần giữ trước khi thực hiện. API vẫn giữ log server nhưng endpoint snapshot hiện chỉ truy hồi cửa sổ gần nhất, không mặc định phục hồi mọi log local đã mất. Không cần gỡ app cho mỗi lần cập nhật sau nếu vẫn dùng đúng khóa và cấu hình phù hợp.

Mỗi lần phát hành mới, tăng `FALLDETECT_VERSION_CODE` và giữ nguyên keystore/alias. Ví dụ:

```powershell
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_VERSION_CODE=2" "-PFALLDETECT_VERSION_NAME=1.0.1" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Đừng copy nguyên số `1` cho mọi bản đã phân phối. `versionName` là nhãn hiển thị, còn `versionCode` là số Android/Google Play dùng cho thứ tự phiên bản. Việc ký khóa riêng không tự tạo cơ chế cập nhật app qua mạng; cần phân phối APK mới hoặc dùng kênh cửa hàng theo thiết kế.

Nếu phát hành qua Google Play, định dạng upload thường là AAB (`:app:bundleRelease`) và cần thiết lập Play App Signing/upload key theo quy trình cửa hàng. Hướng dẫn này tập trung file APK cài trực tiếp.

## 7. Tạo APK trên GitHub Actions

### 7.1. Workflow phải có trong default branch

Workflow là `.github/workflows/android-release-apk.yml`, tên **Android release APK**, chỉ nhận `workflow_dispatch`. GitHub yêu cầu workflow dispatch có mặt trên **default branch** để dùng giao diện chạy thủ công.

Repo hiện có default branch thường là `main`. Nếu file mới chỉ nằm trong `updateApp`, hãy tạo PR gộp thay đổi sang `main` trong **fork của bạn** trước, hoặc xác nhận default branch thực tế trong Settings. Không cần gộp sang repo gốc của người khác để build APK trong fork.

Khi workflow đã xuất hiện trên default branch, nút **Run workflow** cho chọn nhánh cần build; chọn `updateApp` hoặc `main` có cấu hình ký release. Nếu fork đang tắt Actions, bật tính năng Actions trong chính fork theo quyền của tài khoản bạn.

### 7.2. Lưu khóa và mật khẩu vào GitHub Secrets

Trên máy đang giữ khóa, tạo chuỗi Base64 vào clipboard:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$env:USERPROFILE\.android\keystores\falldetect-release.p12")) | Set-Clipboard
```

Base64 chỉ là cách biểu diễn file, không mã hóa. Chỉ dán vào GitHub Secret phù hợp, không vào source, issue hoặc PR.

Trong repo **NguyenTuChiBao/radar-fall-detection**: **Settings → Secrets and variables → Actions → New repository secret**, tạo bốn secret:

| Tên secret | Giá trị |
| --- | --- |
| `ANDROID_RELEASE_KEYSTORE_BASE64` | Chuỗi Base64 của đúng file khóa bạn giữ |
| `ANDROID_RELEASE_STORE_PASSWORD` | Mật khẩu keystore |
| `ANDROID_RELEASE_KEY_ALIAS` | `falldetect` hoặc alias của khóa hiện có |
| `ANDROID_RELEASE_KEY_PASSWORD` | Mật khẩu private key; PKCS12 theo hướng dẫn dùng cùng mật khẩu keystore |

Nếu khóa hiện có là JKS, thêm **Actions variable** `ANDROID_RELEASE_STORE_TYPE=JKS`. Mặc định workflow dùng `PKCS12`. Workflow chỉ đọc repository, không cần thêm quyền push Git và không dùng Firebase Admin key để ký Android.

### 7.3. Chạy và tải APK

1. Mở **Actions → Android release APK → Run workflow**.
2. Chọn nhánh có source muốn xuất.
3. Điền `version_code`, `version_name`, chọn kiến trúc.
4. Bấm **Run workflow**, chờ job thành công.
5. Mở lần chạy đó → **Artifacts → FallDetectApp-<version>-<run number>**.
6. Tải ZIP về và giải nén lấy `app-release.apk`.

Workflow kiểm tra secret, dùng Node 22/JDK 21/Android SDK, khôi phục khóa tạm, build release, kiểm tra signature rồi upload APK. File khóa tạm được xóa ở bước cleanup. Artifact giữ 30 ngày theo cấu hình; tải và lưu bản phát hành cần giữ lâu dài.

`git pull` không tải artifact. Muốn build trên máy chỉ cần làm phần 2–5; muốn build trên GitHub cần thiết lập phần 7. Không phải đưa khóa vào Git để đạt một trong hai cách.

## 8. Lỗi thường gặp

| Lỗi | Cách kiểm tra |
| --- | --- |
| `Missing release signing settings` | Chưa tạo file local hoặc thiếu biến/secret; không điền mật khẩu vào file mẫu được commit |
| `Release keystore file does not exist` | Sai đường dẫn tuyệt đối hoặc dùng dấu backslash chưa escape |
| `Cannot validate the release key` | Sai storeType, mật khẩu, alias hoặc certificate chưa hợp lệ/hết hạn |
| Không thấy Run workflow | File chưa có trên default branch hoặc Actions của fork chưa được bật |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | Bản đang cài được ký bằng khóa khác; xem phần 6 trước khi gỡ app |
| `INSTALL_FAILED_INSUFFICIENT_STORAGE` | APK có thể đã build xong, nhưng điện thoại/máy ảo thiếu bộ nhớ để cài |
| Ninja/CMake báo đường dẫn Windows quá dài | Dùng đường dẫn project ngắn hoặc ánh xạ thư mục app thành ổ ngắn trước khi build |
| App yêu cầu Metro | Đang dùng APK debug; kiểm tra lấy đúng `outputs/apk/release/app-release.apk` |

Nếu gặp lại giới hạn đường dẫn CMake trên Windows, có thể ánh xạ chính thư mục app vào ổ ngắn, giữ nguyên repo và Git:

```powershell
subst R: E:\radar\mobile_app\FallDetectApp
Set-Location R:\android
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_VERSION_CODE=1" "-PFALLDETECT_VERSION_NAME=1.0.0" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Chỉ dùng `R:` nếu chưa bị sử dụng. Khi build bằng ổ ánh xạ, lấy APK qua `R:\android\app\build\outputs\apk\release`. Nếu cache native được tạo từ đường dẫn cũ và vẫn gây lỗi, dừng Gradle, xác nhận đúng thư mục rồi chỉ xóa cache sinh ra `.cxx`/`build` trong Android, không xóa source, keystore hoặc dữ liệu app. Giữ đường dẫn build nhất quán giữa các lần chạy.

## 9. Phạm vi bản phát hành

Ký riêng xác nhận danh tính bản cập nhật Android, không tự sửa bảo mật hoặc nghiệp vụ kết nối. App hiện vẫn có API HTTP và credential cố định từ cấu hình thử nghiệm; triển khai rộng cần kế hoạch HTTPS/TLS và xác thực theo người dùng/thiết bị như tài liệu kiến trúc. Không tự đổi endpoint trong lần bổ sung build này.

Kiểm tra lại MQTT, API history, foreground/background/vuốt đóng, quyền thông báo và tiếng chuông trên **APK release** bằng thiết bị thật. Cấu hình Firebase giới hạn theo certificate hoặc các dịch vụ yêu cầu SHA fingerprint cần được cập nhật theo khóa tương ứng; riêng việc dùng FCM không có nghĩa mọi app đều bắt buộc thêm SHA để nhận push.

Môi trường chuẩn bị code không có Android SDK/keystore phát hành của bạn, nên không thể xác nhận một APK production đã được tạo chỉ từ việc kiểm tra Gradle và workflow. Bản APK có chữ ký riêng sẽ được tạo khi bạn build local hoặc chạy Actions sau khi cung cấp khóa theo các bước trên.
