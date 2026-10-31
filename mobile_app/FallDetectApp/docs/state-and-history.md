# Nhật ký bền vững và đồng bộ trạng thái

**Cập nhật 31/10/2026:** khi `format: 'snapshot'` được cấu hình, bảng log lấy
lịch sử máy chủ làm nguồn chung; MQTT/FCM vẫn điều khiển UI/thông báo. Bản nhận
cảnh báo cục bộ được giữ làm dự phòng cùng log cũ, không trộn vào dòng thời
gian máy chủ. Xem [API đang dùng](ec2-history-api.md) và
[sửa bridge EC2](ec2-power-history-fix.md). Phần ghi sự kiện MQTT/FCM cục bộ
bên dưới áp dụng khi tắt chế độ snapshot.

Yêu cầu chuyển mạng cục bộ hiện vẫn hiển thị với nhãn riêng; chúng không phải
xác nhận chuyển mạng thành công. Trạng thái mạng hiện tại chỉ cập nhật qua
`system/network`. Chi tiết [giờ và xác nhận mạng](time-and-network.md).

## Phần app đã triển khai

- AsyncStorage lưu từng sự kiện dưới key `@radar/log/v1/<id>`, gồm ngày giờ,
  nội dung, loại và ID. Không lưu snapshot `isSystemOn`, `radarConnected`,
  `brokerConnected`: dữ liệu cũ không xác nhận được trạng thái thiết bị hiện tại.
- Khôi phục lịch sử trước khi nhận MQTT; khi app trở lại foreground, đọc lại
  bộ nhớ và subscribe lại để yêu cầu retained snapshot từ broker.
- Handler FCM nền đợi ghi lịch sử xong trước khi kết thúc. Nếu bộ nhớ hỏng/đầy,
  vẫn thử hiển thị thông báo; UI nhật ký có thông báo lỗi đọc/ghi.
- Xóa log trong UI cũng xóa bản lưu. Không xóa dữ liệu chỉ để cập nhật APK.
  Gỡ app, Clear app data hoặc Wipe Data máy ảo sẽ xóa nhật ký trên điện thoại.
- MQTT tự kết nối lại sau khi mất kết nối đã thiết lập. Sau thất bại kết nối
  ban đầu, quay lại foreground sẽ thử lại. Chưa nhận được trạng thái thì hiển
  thị chưa xác nhận/đang đồng bộ và không gửi lệnh đảo nguồn dựa vào giá trị đoán.
- Bản tin retained về nguồn chỉ cập nhật trạng thái, không ghi log bật/tắt giả.
  Bản tin té ngã retained bị bỏ qua để không báo động lại sự kiện cũ.

## Cấu hình cần làm trên Pi/AWS (chưa áp dụng lên máy chủ)

App đã subscribe `system/#` và `radar/#`, QoS 1. Publisher cần cung cấp:

| Topic | Payload | QoS | Retain |
| --- | --- | --- | --- |
| `system/power` | `1` = bật, `0` = tắt | 1 | true |
| `system/radar_status` | `connected` / `disconnected` | 1 | true |
| `system/availability` | `online` / `offline` | 1 | true |
| `radar/fall_alert` | `1` khi có sự kiện mới | 1 | false |

Trên client MQTT của **Pi hoặc thành phần biết trạng thái thật**, cấu hình LWT
trước khi connect:

```python
client.will_set('system/availability', 'offline', qos=1, retain=True)
```

Sau mỗi lần kết nối thành công:

1. Đọc lại trạng thái thực của nguồn/radar từ phần cứng.
2. Publish hai trạng thái đó với `qos=1, retain=True`.
3. Publish `system/availability=online` với `qos=1, retain=True`.

Mỗi khi nguồn/radar thay đổi, publish lại trạng thái tương ứng với retain.
Khi ngắt kết nối chủ động, publish availability=offline và chờ gửi xong trước
khi disconnect; LWT chỉ xử lý mất kết nối bất thường. LWT được phát khi broker
phát hiện mất kết nối, không tức thời. Một tiến trình cầu nối AWS vẫn chạy khi
Pi mất kết nối không được tự báo Pi online chỉ vì nó còn kết nối broker.

Đảm bảo broker lưu retained messages qua restart (ví dụ cấu hình persistence
của Mosquitto) và giữ nguyên ACL/xác thực đang dùng. Không retain các lệnh
`app/control/*` hay sự kiện té ngã. Nếu từng retain `radar/fall_alert`, xóa
retained message đó từ công cụ quản trị broker bằng payload rỗng + retain.

Nếu publisher chưa bật retain, app vẫn nhận thay đổi live nhưng có thể tiếp
tục hiện “Đang đồng bộ” sau mở lại cho đến khi có bản tin mới. App không tự
publish trạng thái đoán lên broker để lấp chỗ trống.

## FCM và lịch sử đầy đủ trên AWS

Giữ topic FCM `fall_alerts`. Với cầu nối hiện tại, app lưu message nhận được
ở background. Gửi `data.event_id` ổn định cho mỗi sự kiện và giữ cùng ID khi
retry; nếu thiếu thì dùng `messageId` để chống ghi lại cùng message. Nên gửi
thêm timestamp sự kiện trong lịch sử server. Không chỉ dựa vào chuỗi giờ của
điện thoại. MQTT payload `1` hiện không có ID, nên chưa chống trùng một sự kiện
được giao qua cả MQTT và FCM. Muốn làm việc đó cần nâng giao thức cầu nối để
hai kênh cùng gửi `event_id`. App đã nhận thêm JSON trên `system/events` và
FCM envelope cùng ID; không suy đoán theo vài giây gần nhau.

Không có API/history backend trong repo này. **AsyncStorage không thể phục hồi
sự kiện mà điện thoại chưa từng nhận được** (mất mạng, FCM không giao message,
force-stop Android...). Để có lịch sử đầy đủ:

1. Tiến trình cầu nối trên AWS ghi sự kiện vào DB trước khi gửi FCM. Bản ghi gồm
   `event_id` duy nhất, `device_id`, thời điểm UTC, loại, payload và trạng thái giao.
2. Lưu cả sự kiện nguồn/radar nếu cần lịch sử khi app đóng, thay vì chỉ lưu ngã.
3. Cung cấp API HTTPS có xác thực và kiểm tra quyền theo thiết bị, phân trang
   theo cursor, sắp xếp ổn định và chống ghi trùng `event_id`.
4. Sau khi có URL/schema/cơ chế xác thực thực tế, thêm client sync vào app:
   client đã có khả năng tải các trang sau cursor lúc mở lại, merge theo ID và
   chỉ tiến cursor sau khi ghi bền vững thành công. Tombstone cục bộ giữ mục
   đã xóa không tự quay lại. Cần triển khai server và tích hợp auth để bật client.

Không khai báo endpoint hoặc khóa giả trong app. Phần server API này **chưa triển khai**;
client mặc định tắt. Xem hợp đồng và cấu hình tại [ec2-history-api.md](ec2-history-api.md).

Nếu FCM có trường `notification`, Android có thể tự hiển thị nó khi app nền;
handler Notifee hiện giữ hành vi cũ nên có thể xuất hiện thông báo trùng. Cần
chốt payload: dùng notification do hệ điều hành quản lý hoặc data-only với
Android priority high + Notifee. Không thay đổi cách gửi trên production khi
chưa thử đủ foreground/background/vuốt đóng, và không coi FCM là giao hàng
đảm bảo. App force-stop trong Settings khác với vuốt khỏi đa nhiệm.

## Cài và kiểm tra trên máy phát triển

Thêm module native AsyncStorage nên cần build lại APK, không chỉ Reload Metro:

```powershell
npm ci --include=dev
npm start -- --port 8082 --reset-cache
# Terminal thứ hai, bật máy ảo:
npm run android -- --port 8082 --active-arch-only
```

Không uninstall app/Wipe Data khi thử khả năng giữ log. Kiểm tra:

1. Bật nguồn/nhận ngã → có log → vuốt đóng → mở lại → log còn ngày giờ cũ.
2. Khi chưa có snapshot, app không khẳng định đã tắt nguồn.
3. Có retained trạng thái bật → app nhận lại bật khi subscribe, không thêm log bật giả.
4. Mất MQTT/LWT offline → trạng thái chưa xác nhận/ngoại tuyến; reconnect nhận snapshot mới.
5. Gửi FCM khi app đã vuốt đóng → sau mở lại có log, cùng message ID không tạo bản sao.
6. Xóa log → đóng/mở → mục đã xóa không xuất hiện lại.
7. Điện thoại offline trong lúc có sự kiện → chỉ lịch sử server có thể bổ sung sự kiện bị lỡ.

Tests dùng mock AsyncStorage/FCM/MQTT. Chúng xác minh logic và cold store restart,
không chứng minh Android đã liên kết module native, broker production đã retain
đúng hoặc AWS thực sự giao FCM sau khi vuốt đóng. Các bước trên cần thử trên thiết bị.
