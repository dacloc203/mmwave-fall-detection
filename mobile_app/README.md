[← Quay lại README tổng](../README.md) | [Phân hệ AI](../ai/README.md) | [Raspberry Pi Runtime](../raspberry_pi/README.md)

# Phân hệ Mobile App Ứng dụng giám sát FallDetectApp

Phân hệ `mobile_app/` chứa mã nguồn ứng dụng di động **FallDetectApp** (đặt tại `mobile_app/FallDetectApp/`), phát triển bằng **React Native 0.87.1**, **React 19.2.3** và **TypeScript**. Ứng dụng kết nối tới hệ thống trên Raspberry Pi thông qua MQTT over WebSocket, nhận thông báo đẩy qua Firebase Cloud Messaging (FCM) + Notifee và đồng bộ nhật ký sự kiện từ API lịch sử trên EC2.

## Mục lục

- [Tổng quan và cấu trúc mã nguồn](#tổng-quan-và-cấu-trúc-mã-nguồn)
- [Giao tiếp MQTT FCM và API lịch sử](#giao-tiếp-mqtt-fcm-và-api-lịch-sử)
- [Cài đặt chạy phát triển và kiểm thử](#cài-đặt-chạy-phát-triển-và-kiểm-thử)
- [Đóng gói APK Android](#đóng-gói-apk-android)
- [Tài liệu kỹ thuật chi tiết](#tài-liệu-kỹ-thuật-chi-tiết)

## Tổng quan và cấu trúc mã nguồn

Ngăn xếp công nghệ chính trong [FallDetectApp/package.json](FallDetectApp/package.json):
- **Quản lý trạng thái & điều hướng:** `@reduxjs/toolkit`, `react-redux`, `@react-navigation/native` (Drawer + Bottom Tabs).
- **Truyền thông thời gian thực & cảnh báo:** `paho-mqtt` (WebSocket), `@react-native-firebase/app`, `@react-native-firebase/messaging`, `@notifee/react-native`.
- **Lưu trữ cục bộ:** `@react-native-async-storage/async-storage`.

```text
mobile_app/
├── README.md
└── FallDetectApp/
    ├── README.md                   Hướng dẫn nhanh tại thư mục gốc dự án React Native
    ├── package.json                Dependencies và script npm (Node >= 22.11.0)
    ├── src/
    │   ├── screens/                DashboardScreen.tsx, LogScreen.tsx, SettingsScreen.tsx
    │   ├── components/             ActiveFallAlert.tsx, AlertModal.tsx, StatusPanel.tsx, ConnectionStatus.tsx, GlassCard.tsx
    │   ├── services/               mqttService.ts, alertProtocol.ts, fallAlerts.ts, remoteAlerts.ts,
    │   │                           backgroundAlerts.ts, notifications.ts, historySync.ts, events.ts, clock.ts, logOrder.ts, network.ts
    │   ├── store/                  store.ts, systemSlice.ts, settingsSlice.ts
    │   ├── storage/                logStorage.ts, settingsStorage.ts
    │   ├── config/                 historyApi.ts (cấu hình endpoint lịch sử EC2)
    │   ├── navigation/             AppNavigator.tsx, BottomTabNavigator.tsx
    │   └── theme/                  colors.ts, glassStyle.ts, useAppTheme.ts
    ├── __tests__/                  13 bộ unit test Jest (giao thức cảnh báo, MQTT, historySync, UI)
    ├── android/                    Mã nguồn native Android và cấu hình build Gradle
    ├── ios/                        Mã nguồn native iOS
    └── docs/                       Tài liệu giao thức chi tiết và mã nguồn mẫu bridge EC2 (examples/)
```

## Giao tiếp MQTT FCM và API lịch sử

### MQTT over WebSocket

Cấu hình kết nối tại [mqttService.ts](FallDetectApp/src/services/mqttService.ts) trỏ tới broker `15.134.228.181:9001` (WebSocket). Khi kết nối thành công, ứng dụng subscribe `system/#` và `radar/#` với QoS 1:

- **Nhận trạng thái thiết bị:** Theo dõi `system/availability` (`online`/`offline`), `system/power` (`1`/`0`), `system/radar_status` (`connected`/`disconnected`), `system/network` (`wifi`/`sim`), `system/events` và `system/heartbeat`.
- **Điều khiển từ app:**
  - `app/control/power`: bật/tắt trạng thái giám sát phần mềm trên Pi.
  - `app/control/network`: yêu cầu chuyển tuyến mạng (`wifi`, `sim`, `auto`) khi Pi dùng `SIM_MODE="internet"`.
  - `app/control/alert_ack` và `app/control/alert`: xác nhận đã xử lý cảnh báo té ngã (`dismiss`).

### Cảnh báo lặp qua bridge EC2 và FCM

Hợp đồng bản tin được định nghĩa chung trong [alertProtocol.ts](FallDetectApp/src/services/alertProtocol.ts) cho cả MQTT và FCM:

- Khi Pi phát `radar/fall_alert = 1`, dịch vụ bridge trên EC2 mở một cảnh báo với `alert_id` và `revision`, lưu SQLite và phát nhắc định kỳ mỗi `5 s` qua `system/alert_reminder` và FCM topic `fall_alerts` (kênh thông báo Android `critical_alert`).
- Thao tác bấm mở thông báo không tự xác nhận cảnh báo; người dùng phải bấm nút xác nhận trong hộp thoại để gửi `app/control/alert_ack` (kèm `alert_id`, `revision`) hoặc nhấn nút vật lý trên Pi (`device/alert_ack`).
- Khi app ở nền hoặc bị đóng, Android hiển thị thông báo trực tiếp từ payload FCM hoặc qua handler nền Notifee, đồng thời lọc trùng theo `alert_id` và `reminder_seq`.

### Đồng bộ lịch sử API EC2

Cấu hình tại [historyApi.ts](FallDetectApp/src/config/historyApi.ts) sử dụng chế độ `snapshot` (`GET /api/v1/logs?device_id=pi-01&limit=50`) tới endpoint trên EC2 (`http://15.134.228.181:5000`). Ứng dụng đồng bộ khi mở app/trở lại foreground, sau khi nhận bản tin MQTT live (~1.2 s) và định kỳ mỗi `15 s` khi đang ở foreground. Cấu hình hiện tại dùng HTTP (`allowInsecureHttp: true`) và token tĩnh phục vụ triển khai thử nghiệm; cần chuyển sang HTTPS và token theo phiên đăng nhập khi đưa vào sử dụng rộng rãi.

## Cài đặt chạy phát triển và kiểm thử

Yêu cầu môi trường: **Node.js `>= 22.11.0`**, JDK và Android SDK (hoặc Xcode và CocoaPods đối với iOS).

Chạy các lệnh sau tại thư mục `mobile_app/FallDetectApp/`:

```bash
# 1. Cài đặt dependencies theo package-lock.json
npm ci

# 2. Khởi chạy Metro bundler
npm start

# 3. Build và chạy trên Android / iOS (ở terminal khác)
npm run android
npm run ios

# 4. Chạy unit test Jest (13 file test trong __tests__/) và kiểm tra lint
npm test
npm run lint
```

Đối với iOS trong lần đầu thiết lập hoặc sau khi cập nhật thư viện native:

```bash
bundle install
bundle exec pod install
```

## Đóng gói APK Android

Để tạo bản APK release chạy độc lập không cần Metro server (sử dụng debug keystore có sẵn của project cho bản demo):

```powershell
cd mobile_app\FallDetectApp\android
.\gradlew.bat :app:assembleRelease "-PFALLDETECT_DEMO_APK=true" "-PreactNativeArchitectures=arm64-v8a,x86_64"
```

Tệp APK đầu ra nằm tại `mobile_app/FallDetectApp/android/app/build/outputs/apk/release/app-release.apk`. Khi cần ký bằng khóa phát hành riêng, cấu hình `android/keystore.properties` và bỏ cờ `-PFALLDETECT_DEMO_APK=true`. Nếu gặp lỗi giới hạn độ dài đường dẫn 260 ký tự của CMake trên Windows, xem hướng dẫn ánh xạ ổ đĩa `subst` trong [windows-apk-build.md](FallDetectApp/docs/windows-apk-build.md).

## Tài liệu kỹ thuật chi tiết

| Chủ đề | Tài liệu |
|---|---|
| Giao thức cảnh báo lặp MQTT/FCM | [FallDetectApp/docs/recurring-fall-alerts.md](FallDetectApp/docs/recurring-fall-alerts.md) |
| Hợp đồng API lịch sử EC2 | [FallDetectApp/docs/ec2-history-api.md](FallDetectApp/docs/ec2-history-api.md) |
| Sửa bridge và giới hạn API lịch sử | [FallDetectApp/docs/ec2-power-history-fix.md](FallDetectApp/docs/ec2-power-history-fix.md) |
| Trạng thái nguồn và ngoại tuyến | [FallDetectApp/docs/power-and-availability.md](FallDetectApp/docs/power-and-availability.md) |
| Quản lý trạng thái và lịch sử cục bộ | [FallDetectApp/docs/state-and-history.md](FallDetectApp/docs/state-and-history.md) |
| Đồng bộ đồng hồ và chuyển mạng | [FallDetectApp/docs/time-and-network.md](FallDetectApp/docs/time-and-network.md) |
| Cấu hình thông báo và âm thanh Android | [FallDetectApp/docs/app-settings.md](FallDetectApp/docs/app-settings.md) |
| Hướng dẫn xuất APK demo | [FallDetectApp/docs/build-demo-apk.md](FallDetectApp/docs/build-demo-apk.md) |
| Kiểm tra môi trường build APK Windows | [FallDetectApp/docs/windows-apk-build.md](FallDetectApp/docs/windows-apk-build.md) |
| Mã nguồn mẫu bridge & collector trên EC2 | [ec2_fall_alert_bridge.py](FallDetectApp/docs/examples/ec2_fall_alert_bridge.py), [ec2_mqtt_history.py](FallDetectApp/docs/examples/ec2_mqtt_history.py) |
