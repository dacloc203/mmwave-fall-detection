# Hợp đồng API lịch sử EC2 cho app

## API EC2 đang dùng (cập nhật 31/10/2026)

API hiện đã chạy và app đang cấu hình `format: 'snapshot'` với endpoint
`GET /api/v1/logs?device_id=pi-01&limit=50`. Response thực tế:

```json
{
  "status": "success",
  "device_id": "pi-01",
  "total_records": 1,
  "data": [{
    "id": "log_15", "topic": "system/power", "payload": "1",
    "event_type": "SYSTEM_OFF", "timestamp": "2026-10-28T16:36:23Z"
  }]
}
```

App phân loại từ **topic và payload trạng thái**, nên ví dụ này hiện đúng là
đã bật dù bridge cũ phân loại sai. ID giữ nguyên để sync lại cập nhật nhãn và
timestamp trong Redux/lưu trữ, không tạo bản sao. Đồng bộ lịch sử không điều
khiển trạng thái nguồn hiện tại hoặc phát lại cảnh báo ngã.

`system/availability=offline/online` được nhập thành log kết nối riêng, giữ
`system/power=0` là log tắt hệ thống hiện tại. Để có lịch sử khi điện thoại
đang đóng cần cập nhật collector AWS, xem [nguồn và ngoại tuyến](power-and-availability.md).

Snapshot được kiểm tra đúng envelope/device trước, sau đó xử lý từng hàng
độc lập. Hàng sai topic/payload, thiếu ID/giờ hoặc thuộc thiết bị khác bị bỏ
qua, không ngăn các hàng hợp lệ khác nhập vào lịch sử. Số hàng bỏ qua nằm ở
Redux `skippedHistoryRows` để chẩn đoán; không tạo cảnh báo ngã từ một payload
không phải `1`. Nếu mọi hàng đều không hợp lệ thì lượt sync được báo lỗi,
giữ dữ liệu và thời gian thành công trước đó. Snapshot rỗng hợp lệ vẫn thành
công. Các hàng được sửa ở server có thể nhập lại trong lần poll sau: không
có cursor bị đẩy qua hàng lỗi ở chế độ này.

Ví dụ đã gặp: `radar/fall_alert` payload `wifi` ở log_26, theo sau bởi hai
payload `1` hợp lệ ở log_27/log_28. App bỏ riêng log_26, vẫn hiện hai cảnh
báo ngã và log Wi-Fi/SIM. Không cần xóa DB hoặc dữ liệu app để phục hồi.

Trong chế độ snapshot, bảng lịch sử hiện bản ghi máy chủ cùng **yêu cầu chuyển
mạng trên điện thoại**, có nhãn riêng để phân biệt yêu cầu với xác nhận thực
tế. Hai loại này không bị gộp thành một sự kiện chỉ theo khoảng thời gian.
Log MQTT/FCM cũ
không có ID chung vẫn nằm trên điện thoại nhưng không trộn vào bảng này.
MQTT vẫn cập nhật trạng thái và phát cảnh báo; FCM vẫn hiện thông báo khi app
đóng. Các bản nhận cảnh báo được lưu cục bộ làm dự phòng nhưng không hiển thị
thêm thành sự kiện máy chủ. Nếu collector không ghi được sự kiện vào DB thì
API không thể bổ sung sự kiện đó vào bảng lịch sử máy chủ. Khi tắt chế độ
snapshot có thể xem lại log cục bộ. Không gộp hai sự kiện theo thời gian gần nhau.

App sync khi mở/trở lại foreground, sau bản tin MQTT live khoảng 1,2 giây và
15 giây/lần khi ở foreground (để bắt kịp bridge ghi DB trễ). Đây là các khoảng
chờ triển khai, không phải cam kết giao nhận thời gian thực. Polling dừng khi
app ra background; lịch sử đã tải vẫn được giữ nếu API lỗi.

Các hàng sắp xếp timestamp giảm dần, ID số giảm dần khi cùng thời điểm. Hiển
thị luôn tính lại từ timestamp theo múi giờ thiết bị, không dùng chuỗi giờ cũ
đã lưu dưới timezone khác. API cần timestamp có Z hoặc offset rõ ràng.
"Đã đồng bộ" dùng HTTP Date khi có, thay vì trộn giờ máy chủ với đồng hồ
Android. App dùng mẫu so sánh đồng hồ cho giờ yêu cầu cục bộ; không sửa timestamp sự
kiện API hay đồng hồ hệ điều hành. Xem [kiểm tra giờ và mạng](time-and-network.md).
Thời gian thành công gần nhất vẫn hiển thị khi lượt thử mới đang chạy hoặc
thất bại; chỉ cập nhật sau khi ghi lịch sử hợp lệ thành công. Nếu chưa từng
sync thành công thì UI hiện trạng thái chờ/lỗi, không tạo một thời gian giả.

API này chỉ trả 50 hàng mới nhất, chưa có phân trang. Có thể bỏ lỡ lịch sử
cũ nếu hơn 50 sự kiện phát sinh giữa hai lượt sync. Xem
[sửa bridge và giới hạn API](ec2-power-history-fix.md) trước khi triển khai tiếp.

Deployment hiện dùng HTTP và credential cố định có sẵn trong cấu hình từ
commit tích hợp API. `allowInsecureHttp: true` chỉ duy trì tương thích server
hiện tại; khi có HTTPS đổi baseUrl và bỏ cờ này. Callback getAccessToken vẫn
là điểm tích hợp xác thực. Cần chuyển sang HTTPS và token theo session trước
khi dùng rộng rãi; không đưa thêm AWS/Firebase Admin key vào app.

## Giao thức cursor tùy chọn cho bước nâng cấp server

Phần dưới mô tả client `format: 'cursor'` (cũng là giá trị mặc định nếu không
khai báo format), **không phải endpoint EC2 hiện đang triển khai**. Giữ để
nâng cấp sang lịch sử phân trang, sự kiện có ID chung giữa MQTT/FCM/API.

## Cấu hình app khi server sẵn sàng

Khi chuyển server sang giao thức cursor, sửa `src/config/historyApi.ts`:

- `format`: `cursor`.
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
- `availability_changed`: trường `online` bắt buộc boolean; đây là trạng
  thái liên lạc, không phải phép đo nguồn điện. FCM data dùng online="false"
  hoặc online="true"; bản tin không đủ metadata không được coi là té ngã.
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

> **Cập nhật 11/12/2026:** Pi và bridge hiện không publish `system/events` và
> bridge chỉ gửi FCM cho cảnh báo ngã (FALL_ALERT/FALL_RESOLVED). App đã bỏ
> nhánh xử lý `system/events` và thông báo FCM trạng thái (power_changed,
> radar_status, network_switch, availability_changed); FCM mang type khác loại
> ngã bị bỏ qua, không hiện thành cảnh báo ngã. Phần dưới đây là thiết kế cũ,
> giữ để tham khảo nếu sau này bổ sung lại phía máy chủ.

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
