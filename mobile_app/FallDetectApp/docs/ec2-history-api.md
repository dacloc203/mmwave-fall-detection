# Hợp đồng API lịch sử EC2 cho app

Trạng thái triển khai: client React Native đã có, **server chưa có trong repo**.
API mặc định tắt; không có HTTP request thật tới EC2 từ cấu hình mặc định.
Mosquitto không tự cung cấp REST API hoặc lịch sử DB.

## Cấu hình app khi server sẵn sàng

Sửa `src/config/historyApi.ts`:

- `baseUrl`: HTTPS origin/path prefix thực tế, không có query, fragment hay user/password.
- `deviceId`: ID thiết bị thực tế, ví dụ `pi-01` (chữ/số, gạch ngang/gạch dưới).
- `getAccessToken`: lấy access token ngắn hạn từ tầng đăng nhập/session thực tế.
  Mặc định trả null: app không gửi yêu cầu ẩn danh. Callback này là điểm tích
  hợp, **không phải một màn hình đăng nhập đã được triển khai**.

Không đặt AWS key, Firebase Admin key hoặc bearer token cố định vào mã nguồn.
Không lưu token vào AsyncStorage của nhật ký. Server phải xác thực token đúng
issuer/audience/expiry và kiểm tra người dùng được quyền xem deviceId.
App hiện có một cấu hình thiết bị cho mỗi bản build. Khi bổ sung nhiều tài
khoản/thiết bị cần tách dữ liệu cục bộ và chính sách logout tương ứng.

## GET /v1/devices/{deviceId}/events?limit=100&cursor={opaque}

Request:

```http
Authorization: Bearer <short-lived-access-token>
Accept: application/json
```

Lần đầu không có tham số cursor. Lần sau dùng nguyên cursor từ server.
Response JSON, tối đa 100 sự kiện/trang:

```json
{
  "events": [
    {
      "event_id": "uuid-global-power-1",
      "device_id": "pi-01",
      "type": "power_changed",
      "power": true,
      "occurred_at": "2026-10-28T01:00:00Z"
    },
    {
      "event_id": "uuid-global-fall-2",
      "device_id": "pi-01",
      "type": "fall",
      "occurred_at": "2026-10-28T01:05:00Z"
    }
  ],
  "next_cursor": "opaque-watermark-page-1",
  "has_more": false
}
```

Các loại sự kiện:

- `power_changed`: trường `power` bắt buộc boolean.
- `radar_status`: trường `connected` bắt buộc boolean.
- `fall`: không cần giá trị boolean.
- Mọi sự kiện có event_id duy nhất toàn hệ thống, device_id đúng thiết bị và
  occurred_at theo ISO UTC kết thúc bằng Z. Thời điểm do nguồn/server xác nhận,
  không tạo lại thời gian mỗi lần retry.

`next_cursor` luôn là string không rỗng, tối đa 2048 ký tự, kể cả trang cuối.
Với trang rỗng cuối cùng có thể trả lại cursor hiện tại. Khi có sự kiện mới
hoặc còn trang tiếp, cursor phải tiến lên. `has_more=true` cần có ít nhất một
sự kiện. Các trường hợp khác app giữ checkpoint cũ và báo chưa đồng bộ được.

Cursor nên dựa trên sequence ghi DB tăng dần, có ràng buộc theo thiết bị. Đừng
chỉ dùng thời gian xảy ra sự kiện: bản tin đến muộn hoặc đồng hồ Pi lệch có
thể bị bỏ qua. Trang retry phải đọc lại được, event_id giữ nguyên; không tạo
ID mới cho cùng sự kiện khi gửi FCM/MQTT hoặc trả API. Server chỉ trả những
sự kiện đã ghi DB, dùng UNIQUE(event_id) để xử lý QoS 1/FCM retry.

401/403: yêu cầu xác thực/cấp quyền lại. 5xx, timeout, dữ liệu sai hoặc lỗi bộ
nhớ: giữ log/cursor đã lưu và cho phép thử lại. App timeout mỗi request sau
15 giây; giới hạn 50 trang mỗi lượt để tránh loop vô hạn, lượt kế tiếp tiếp
tục từ checkpoint đã lưu. Endpoint cần trả trực tiếp JSON qua HTTPS, không
redirect tới trang đăng nhập. Hành vi redirect của fetch phụ thuộc React Native;
client cũng từ chối dữ liệu trả về từ origin khác origin đã cấu hình.

## Sự kiện live và lịch sử dùng chung ID

Pi/AWS publish payload sự kiện như JSON trên `system/events`, QoS 1,
retain=false. Không dùng sự kiện lịch sử để cập nhật trạng thái nguồn hiện tại:
trạng thái vẫn đi qua các retained topic `system/power`, `system/radar_status`,
`system/availability` như tài liệu state-and-history.md.

Khi AWS gửi FCM cùng sự kiện, cho các trường vào `data`. FCM data dùng string,
ví dụ `power: "true"`, `connected: "false"`. App chuẩn hóa thành boolean rồi
lưu cùng ID `event:<event_id>`. Payload FCM cũ (không đủ envelope) vẫn lưu
cảnh báo ngã theo event_id/messageId như trước.

`system/events` hiện dùng để ghi log, không phát thông báo hoặc thay đổi
nguồn/radar trong UI. Kênh `radar/fall_alert=1` cũ vẫn phát cảnh báo live như
trước. Nếu gửi cả legacy event không ID và structured event cho cùng một việc,
app không thể biết chắc đó là một sự kiện: cần chọn một nguồn log chuẩn khi
nâng cấp publisher. Không tự loại trùng theo vài giây gần nhau vì có thể bỏ
mất hai lần ngã khác nhau.

## Xóa và checkpoint

App lưu từng event trước, cập nhật cursor sau khi toàn trang ghi thành công.
API, FCM và structured MQTT dùng chung ID. Xóa trên điện thoại tạo tombstone
cục bộ, nên tải lại trang hoặc nhận lại cùng event không làm log xuất hiện lại.
Việc xóa này không xóa dữ liệu AWS, không ảnh hưởng điện thoại khác. Các sự kiện
chưa từng tải về vẫn có thể xuất hiện trong lần sync sau. Uninstall/Clear Data
xóa cả dữ liệu, tombstone và cursor trên điện thoại: lần cài mới tải lại server.

Lịch sử API không bao giờ kích hoạt còi/modal ngã cũ hay đổi nguồn hiện tại.
Nếu API chưa cấu hình, UI hiện "Lịch sử đang lưu trên điện thoại"; nếu cấu
hình thì có nút Đồng bộ lại và trạng thái/lần đồng bộ thành công. Lỗi API
không chặn MQTT/FCM hoặc xóa lịch sử cục bộ. Đồng bộ tự chạy khi app mở hoặc
trở lại foreground, không phải một background service chạy liên tục.

## Thử nghiệm thực tế sau khi triển khai EC2

1. Giữ app đóng, tạo sự kiện bật/tắt ở Pi. Xác minh DB EC2 có ID và thời gian thật.
2. Mở app đã cấu hình HTTPS/auth/device: kiểm tra API nhận cursor, trả các trang.
3. Kiểm tra lịch sử được bổ sung nhưng không bật/tắt nguồn hoặc phát lại báo động.
4. Gửi cùng event qua MQTT/FCM/API: có đúng một log với cùng ID.
5. Xóa log, chạy Đồng bộ lại: mục đã xóa không xuất hiện lại.
6. Mất mạng/401/500/lỗi lưu trữ giữa trang: lịch sử cũ còn và checkpoint không
   vượt qua trang chưa ghi xong. Khôi phục rồi thử lại.

Các tests tự động hiện dùng HTTP/AsyncStorage/MQTT/FCM mock. Chúng không xác
nhận EC2 đã có API, IAM, TLS, xác thực hay database chạy thật.
