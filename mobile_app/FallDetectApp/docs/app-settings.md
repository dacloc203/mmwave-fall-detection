# Cài đặt hệ thống

Mở menu góc trên trái → **Cài đặt hệ thống**. Trang cài đặt thay cho màn hình
trống trước đây, gồm thông báo đẩy, âm thanh, chủ đề sáng/tối và giới thiệu.

## Thông báo đẩy

- Lựa chọn lưu tại AsyncStorage `@radar/settings/v1`, độc lập với nhật ký.
- Khi bật, tạo/giữ kênh `critical_alert`, xin quyền nếu người dùng vừa bật và
  subscribe topic FCM `fall_alerts` bằng API modular của Firebase v26.
- Khi tắt, lưu lựa chọn trước, hủy các thông báo đang hiển thị và unsubscribe
  topic. Không tự subscribe lại khi mở app nếu lựa chọn đang tắt.
- Firebase cần mạng để áp dụng subscription. Nếu chưa cập nhật được, trang
  cài đặt báo lựa chọn đã lưu và cho thử lại bằng **Cập nhật nhận thông báo**;
  app cũng thử lại khi trở về foreground. Message đã gửi/đang chờ trước khi
  unsubscribe hoàn tất có thể vẫn tới điện thoại.
- Thông báo do Notifee hiển thị kiểm tra lựa chọn đã lưu trên mỗi lần nhận,
  kể cả trong headless/background runtime chưa có Redux hoặc giao diện.
- Tắt push không tắt giám sát, MQTT, modal cảnh báo đang mở hay log. Receipt
  FCM đã nhận vẫn được ghi trước khi quyết định hiển thị; các sự kiện khi app
  đóng và đã unsubscribe được lấy lại qua API lịch sử EC2 khi mở app.
- Nếu Android chặn quyền app/kênh, bật công tắc trong app chưa đủ: dùng nút
  **Mở quyền thông báo**. Hệ điều hành luôn có quyền quyết định hiển thị.

## Âm thanh trên Android

Chọn **Chọn âm thanh cảnh báo** → màn hình kênh **Cảnh báo khẩn cấp** của
Android → mục âm thanh. Người dùng chọn chuông có trên máy, chế độ im lặng,
rung/âm lượng tùy phiên bản Android. Dùng **Gửi thông báo nghe thử** để kiểm
tra. Nút nghe thử bị tắt khi app tắt push hoặc Android đang chặn thông báo.

Android quản lý âm thanh theo notification channel, không cho app tự đổi
sound của một channel đã tạo. Vì vậy app mở màn hình chọn âm thanh chính
thức thay vì hiển thị bộ chọn trong app rồi hứa phát được một âm khác.
Âm đã chọn được Android lưu; app không xóa/tạo lại channel để đặt lại chuông.
Đây là phần tùy chỉnh âm thanh cho Android; trên iOS nút mở cài đặt thông
báo của ứng dụng theo khả năng hệ điều hành, không cung cấp bộ chuông riêng.

Manifest khai báo `com.google.firebase.messaging.default_notification_channel_id`
trỏ tới `critical_alert`, để FCM tự hiển thị cũng sử dụng cùng lựa chọn chuông.
Nếu bridge chỉ định channel_id khác thì phải đổi về `critical_alert` hoặc bỏ
chỉ định đó. Không đưa Firebase Admin key/token server vào app để đổi payload.

FCM có trường `notification` đã được hệ điều hành hiển thị khi app chạy nền:
handler không gọi Notifee lần hai. Với data-only, handler ghi receipt rồi gọi
Notifee sau khi kiểm tra lựa chọn. Để toàn bộ việc hiển thị được app quyết
định, bridge có thể dùng data-only với Android priority high; vẫn phải thử
foreground/background/vuốt đóng trên điện thoại thật trước khi đổi server.

Không thể kiểm soát thông báo server gửi thẳng tới token/topic khác chỉ bằng
unsubscribe `fall_alerts`. Cầu nối hiện dùng topic này cần tiếp tục thống nhất.
Khi app tắt push mà nhận được notification payload tồn đọng, handler cố hủy
các thông báo đã hiện; việc OS hiển thị trước khi JS chạy vẫn do OS quản lý.

## Chủ đề và giới thiệu

Chủ đề Sáng/Tối được lưu cùng cài đặt, áp dụng tức thời cho trang giám sát,
nhật ký, drawer, thanh tab, modal, trang cài đặt và nội dung giới thiệu.
Khi mở lại, app đọc lựa chọn đã lưu trước khi hiển thị navigator.

Giới thiệu trình bày mục đích ứng dụng, radar XM125/Raspberry Pi và kết nối
AWS/Firebase. Có thể đóng bằng nút Đóng hoặc nút Back của Android.

## Build và kiểm tra thực tế

Cần build/cài lại APK vì có thay đổi manifest, không chỉ refresh Metro:

```powershell
cd E:\radar
git switch updateApp
git pull --ff-only origin updateApp
cd mobile_app\FallDetectApp
npm run android -- --port 8082 --active-arch-only
```

Giữ Metro chạy ở cổng 8082 như quy trình hiện tại. Không cần cài thêm thư viện.

1. Chọn Tối, vào Giám sát/Nhật ký/menu: nền và chữ đổi đúng, vẫn đọc được.
2. Đóng/mở lại app: chủ đề và công tắc push giữ nguyên.
3. Tắt push, gửi `radar/fall_alert=1`: giám sát/log cập nhật, không phát thêm
   thông báo Notifee. Kiểm tra FCM chỉ sau khi unsubscribe hoàn tất.
4. Bật push/cấp quyền, thử MQTT và FCM sau khi vuốt đóng app.
5. Đổi chuông trong cài đặt Android, quay về app và nghe thử; mở lại app vẫn
   giữ chuông. Thử riêng FCM notification và data-only để tránh báo trùng.
6. Mở Giới thiệu và đóng bằng nút Đóng/Back.

Các kiểm thử tự động dùng native mocks. Chưa xác nhận tiếng chuông, quyền OS,
FCM thật hay APK bằng emulator/thiết bị trong môi trường cloud.
