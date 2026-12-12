# Đồng hồ và log chuyển Wi-Fi/SIM

## Kết quả kiểm tra ngày 31/10/2026

- API trả `log_19.timestamp = 2026-10-31T05:38:00Z`, tương ứng 12:38:00 ở
  Việt Nam. App không cộng thêm một phút vào timestamp này.
- HTTP Date của EC2 khớp với đồng hồ kiểm tra độc lập tại thời điểm gọi API.
  Ảnh chụp lại có "Đã đồng bộ: 12:37:09" vì dòng đó dùng Date.now() của máy
  ảo, trong khi các hàng lịch sử dùng thời gian từ EC2. Hai đồng hồ cần được
  đối chiếu, không thể sửa bằng cộng/trừ múi giờ vào DB.
- Kết quả người dùng gửi: Android 05:43:01 UTC, Windows 05:43:29 UTC. Vì hai
  lệnh không chạy đồng thời, không đủ để kết luận chính xác lệch 28 giây.
- API tại lúc kiểm tra có 19 hàng, không có hàng `system/network`.
- Dashboard cũ chỉ gửi `app/control/network`, đổi state cục bộ và ghi thành
  công ngay. Server chỉ subscribe `system/network`, chưa thể biết lệnh đó
  đã được thực hiện. Bộ lọc server-only trước đó đã ẩn các hàng cục bộ này.

## App hiện xử lý thế nào

- Dòng "Đã đồng bộ" dùng HTTP Date khi server có trả; nếu thiếu thì ghi rõ
  dùng giờ thiết bị. Tất cả thời điểm vẫn hiển thị theo múi giờ Android.
- Lấy mẫu chênh lệch server/Android trong cùng HTTP request; ước lượng độ
  không chắc chắn từ độ trễ request và độ chính xác 1 giây của HTTP Date.
  Mẫu này phục vụ ước tính giờ yêu cầu cục bộ, không phải đồng bộ NTP.
  Theo yêu cầu giao diện, không hiển thị dòng cảnh báo đồng hồ nhanh/chậm
  hoặc dòng mô tả nguồn lịch sử; phần đồng bộ hiện thời gian và nút Đồng bộ lại.
  Request trên 10 giây hoặc đồng hồ nhảy trong lúc request không được dùng
  làm mẫu hiệu chỉnh giờ yêu cầu.
- Không chỉnh timestamp API, không sửa giờ Android và không ép ngày giờ
  tương lai thành "bây giờ". Nếu timestamp API sai thì phải sửa tại nguồn.
- Yêu cầu chuyển mạng được lưu cục bộ với nhãn **Yêu cầu trên điện thoại**;
  khi có mẫu đồng hồ đáng tin cậy trong 5 phút gần nhất thì dùng giờ ước tính
  theo máy chủ, nếu không dùng giờ thiết bị và ghi rõ. Mốc 5 phút là giới hạn
  dùng lại mẫu ở client, không đảm bảo đồng hồ không trôi trong khoảng đó.
- Log mạng cũ với hai thông điệp optimistic đã biết được hiển thị lại dưới
  dạng yêu cầu cũ, giữ nguyên ID/ngày giờ. Không giả định tất cả lệnh cũ đều
  thành công, không xóa log/tombstone hay sửa hàng lịch sử không liên quan.
- Nút chuyển mạng không đổi trạng thái mạng thật ngay lập tức. Sau khi gửi
  thành công, UI hiện chờ xác nhận. Gửi MQTT thất bại không tạo log thành công.
- API `system/network` được phân loại từ topic/payload, kể cả bridge ghi sai
  event_type. Lịch sử API chỉ bổ sung log, không đặt mạng hiện tại theo log cũ.

## Kiểm tra và đồng bộ đồng hồ Android

Mở Cài đặt ngày giờ trên máy ảo:

```powershell
adb shell am start -a android.settings.DATE_SETTINGS
```

Bật ngày/giờ tự động, kiểm tra múi giờ Việt Nam (UTC+07:00) và Internet của
máy ảo. Kiểm tra Windows cũng đang đồng bộ giờ. Nếu emulator bị chậm sau khi
resume snapshot, đóng emulator rồi dùng **Cold Boot Now** trong Device Manager.
Không cần Wipe Data: thao tác đó xóa dữ liệu app.

Đối chiếu lại bằng một block PowerShell để biết thời gian hai lệnh cách nhau:

```powershell
$pcBefore = [DateTimeOffset]::UtcNow
$androidTime = adb shell date -u
$pcAfter = [DateTimeOffset]::UtcNow
"PC before: $($pcBefore.ToString('o'))"
"Android:   $androidTime"
"PC after:  $($pcAfter.ToString('o'))"
```

Giờ Android nên nằm gần khoảng PC before/after (có sai số 1 giây của lệnh
date). Sau đó bấm Đồng bộ lại để kiểm tra thời gian máy chủ trên màn hình.

## Xác nhận mạng từ Pi và lưu EC2

Giữ nguyên topic lệnh:

```text
app/control/network  -> wifi hoặc sim
```

Sau khi Pi **đã chuyển mạng và kiểm tra kết nối thành công**, Pi publish
trạng thái thực tế (giữ lại để app mở lại nhận được trạng thái):

```python
# Chỉ đặt đoạn này sau khi thao tác chuyển kết nối đã thành công.
client.publish("system/network", "sim", qos=1, retain=True)
# Khi dùng Wi-Fi thành công: payload="wifi".
```

Đừng publish `system/network` trực tiếp từ nút app để giả lập thành công.
Bridge hiện có subscription `system/network`: nó phải ghi bản tin live vào
SQLite, dùng helper `examples/ec2_mqtt_history.py`. Retained gửi lại khi
subscribe chỉ phục hồi trạng thái, không tạo sự kiện chuyển mạng mới. Các
subscriber đang kết nối vẫn nhận publish mới như bản tin live.

Kiểm tra trên EC2 bằng cấu hình đăng nhập Mosquitto đang dùng, ví dụ broker
localhost không xác thực như đoạn bridge đã cung cấp:

```sh
mosquitto_sub -h localhost -p 1883 -t system/network -v
```

Thao tác chuyển mạng thật: phải thấy wifi/sim trên topic, sau đó có hàng
`system/network` trong DB/API. App hiện cả yêu cầu cục bộ và xác nhận máy chủ
với hai mô tả khác nhau. Khi Pi tự chuyển Wi-Fi sang SIM, chỉ cần xác nhận,
không cần có một yêu cầu từ app. Nếu không có bản tin/topic hoặc hàng DB thì
app không thể tạo lịch sử đã xác nhận thay cho Pi/bridge.

## Mô phỏng xác nhận bằng MQTT Explorer

MQTT Explorer là một MQTT client: broker/app có thể nhận bản tin đúng định
dạng như bản tin từ Pi. Đây là kiểm thử phần mềm, không chứng minh phần cứng
thật đã đổi đường truyền. Kết nối cùng broker, chọn payload **raw**:

| Topic | Payload | Ý nghĩa |
| --- | --- | --- |
| `app/control/network` | `sim` hoặc `wifi` | Yêu cầu đổi mạng, chưa phải xác nhận |
| `system/network` | `sim` | Mô phỏng thiết bị xác nhận dùng SIM 4G |
| `system/network` | `wifi` | Mô phỏng thiết bị xác nhận dùng Wi-Fi |
| `radar/fall_alert` | `1` | Mô phỏng phát hiện ngã, không xác nhận mạng |

Để kiểm tra: giữ app và bridge đang chạy, chọn SIM trên app, rồi publish
`system/network` với raw `sim`, QoS 1 và Retain bật. App nhận được xác nhận sẽ
đổi trạng thái sang SIM 4G và hết chờ yêu cầu. Bridge ghi sự kiện live vào DB;
sau sync xuất hiện thêm log xác nhận mạng bên cạnh log yêu cầu trước đó.
Không có Pi thì MQTT Explorer đóng vai Pi để gửi phản hồi này.

Retain giúp app mở lại nhận được trạng thái cuối. Bản retained gửi lại khi
subscribe không phải một thao tác mới và không được ghi thêm thành sự kiện.
Không bật Retain cho `radar/fall_alert`.

Kiểm tra lại ô Topic khi chuyển giữa các bài thử: `wifi`/`sim` thuộc
`system/network`; `radar/fall_alert` chỉ dùng raw `1` cho cảnh báo. Đã quan
sát thấy DB cũ ghi `radar/fall_alert=wifi` thành FALL_DETECTED vì bridge chỉ
kiểm tra tên topic. Helper bridge trong `examples/ec2_mqtt_history.py` đã
kiểm tra cả payload và bỏ bản tin này; cần áp dụng lên EC2 để ngăn hàng sai
mới. App xử lý riêng từng hàng snapshot nên hàng sai cũ không chặn lịch sử
khác và không bị diễn giải thành một lần té ngã.


## Lệnh chọn mạng từ app (cập nhật 11/12/2026)

App gửi `app/control/network` (QoS 0, retain=false) với một trong ba giá trị mà Pi hỗ trợ:

| Lựa chọn trên app | Payload | Hành vi trên Pi |
| --- | --- | --- |
| Mạng Wi-Fi | `wifi` | Về Wi-Fi ngay nếu kiểm tra Internet qua Wi-Fi gần nhất thành công, sau đó chạy chế độ tự động. Nếu chưa có kiểm tra thành công, Pi bỏ qua lệnh. |
| Mạng 4G (SIM A7680C) | `sim` | Bật/giữ PPP qua SIM, không tự quay về Wi-Fi cho tới lệnh khác. |
| Tự động (Mặc định) | `auto` | Wi-Fi ưu tiên, chuyển 4G khi mất Wi-Fi hoặc WAN lỗi 3 lần, quay lại khi Wi-Fi ổn định 30 giây. |

- Chọn đúng mạng đang dùng hoặc chọn `auto`: app không chờ xác nhận, chỉ ghi nhật ký yêu cầu.
- Các trường hợp khác: thẻ mạng hiện "ĐANG YÊU CẦU" tới khi `system/network` xác nhận. Nếu sau 45 giây (Wi-Fi) hoặc 180 giây (4G) chưa có xác nhận, app thôi hiển thị đang yêu cầu, ghi nhật ký cảnh báo "Thiết bị chưa chuyển sang … sau … giây" và thẻ hiện "Thiết bị chưa chuyển mạng" cho tới bản tin mạng kế tiếp.
