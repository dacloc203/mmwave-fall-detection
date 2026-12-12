# Phân biệt tắt giám sát và mất liên lạc với thiết bị

| Trường hợp | Bản tin | Nguồn/radar trên app | Log |
| --- | --- | --- | --- |
| Bấm tắt trên app, ESP còn điện | `system/power=0` | ĐÃ TẠM DỪNG / ĐANG TẠM DỪNG (thẻ "Chế độ giám sát") | Đã tạm dừng giám sát |
| Rút điện, mất điện đầu cấp hoặc mất mạng làm ESP mất MQTT | Broker phát `system/availability=offline` | THIẾT BỊ NGOẠI TUYẾN; nguồn có chú thích Chưa xác nhận được nguồn cấp | Thiết bị mất kết nối, chưa xác nhận được nguồn cấp |
| ESP kết nối lại | `system/availability=online` | Chờ/nhận lại power và radar retained để xác nhận trạng thái hiện tại | Thiết bị đã kết nối với máy chủ |

Không đổi offline thành power=0. Broker không thể phân biệt cáp bị rút, đầu
cấp hết điện, Wi-Fi mất hoặc đường truyền Internet bị ngắt chỉ từ một LWT.
Nếu ESP vẫn có điện từ nguồn khác, ví dụ nguồn dự phòng/USB khác, LWT cũng
không phát hiện được một đường nguồn riêng bị hỏng. Muốn xác nhận mất điện
thực sự cần tín hiệu giám sát nguồn hoặc phần cứng còn điện để báo lại.

## Firmware hiện có

Bản ESP32 đã cung cấp cấu hình CONNECT Last Will topic `system/availability`,
payload `offline`, QoS 1, Retain=true. Khi kết nối thành công, ESP gửi online
trước power/radar và publish trạng thái power 1/0, radar connected/disconnected.
Không cần sửa firmware cho phần ghi log này; không thay đổi file ESP32 trong
repo hoặc bản sketch người dùng đã tải.

Khi mất điện, phải chờ broker phát hiện TCP/keepalive hết hạn mới có LWT.
Với keepalive 15 giây trong sketch, phát hiện thường mất vài chục giây rồi
thêm thời gian bridge ghi DB/app sync; không phải log tức thời lúc điện áp
vừa mất. Không gửi `system/power=0` từ app để giả lập một lần rút nguồn.

## Bắt buộc cập nhật collector trên EC2 để lưu khi app đóng

Chỉ pull code app chưa đủ. Collector cũ mà người dùng đã cung cấp chỉ
subscribe power/network/fall, nên không ghi được Last Will. Cần dùng helper
`docs/examples/ec2_mqtt_history.py` mới và thêm subscription availability.
Helper chỉ dùng SQLite/Python chuẩn, không triển khai API mới, không đổi
xác thực/FCM. Các bước sau cần áp dụng trong chương trình bridge đang chạy
trên EC2; phiên làm việc này chưa đăng nhập hay triển khai lên EC2.

1. Chép helper mới cạnh file bridge Python hiện có trên EC2.
2. Thêm import và dùng subscription trong callback on_connect hiện tại:

```python
from pathlib import Path
from ec2_mqtt_history import record_mqtt_message, subscribe_history_topics

# Kiểm tra đúng đường dẫn DB API đang đọc; không tạo nhầm một DB khác.
DB_PATH = Path(__file__).resolve().with_name("iot_logs.db")

def on_connect(client, userdata, flags, rc):
    subscribe_history_topics(client)
    # Giữ các subscription khác của chương trình nếu đang có.
```

Nếu đang dùng callback Paho v2, giữ chữ ký callback v2 hiện có và chỉ thay
phần subscription. Helper subscribe power, network, availability và fall
với QoS 1; không thay username/password, kết nối hoặc client ID đang chạy.

3. Trong on_message, **thay phần INSERT SQLite cũ**, không ghi cả hai lần:

```python
payload = msg.payload.decode("utf-8").strip()
record_mqtt_message(str(DB_PATH), msg.topic, payload, retained=msg.retain)
```

Giữ xử lý lỗi của chương trình. Giữ phần gửi FCM đang có; chỉ phát cảnh báo
ngã nếu `msg.topic == "radar/fall_alert"` và `payload == "1"`. Không gán mọi
message mới thành một cảnh báo ngã. Không khởi chạy thêm collector song song
với collector cũ; restart đúng dịch vụ đang chạy để dùng callback mới.

API hiện SELECT các hàng trong logs nên có thể trả thêm hàng mới mà không
đổi endpoint. API cần trả nguyên topic/payload/id/timestamp như trước.

## Loại trùng và thời gian

- Helper lưu baseline trong mqtt_last_state. Retained chỉ khôi phục trạng
  thái, không ghi một lần mất điện mới vào giờ collector vừa khởi động.
- Live offline/online ghi DEVICE_OFFLINE/DEVICE_ONLINE; lặp cùng trạng thái
  không tạo thêm hàng, kể cả sau restart. Tắt giám sát chỉ ghi SYSTEM_OFF và
  không đổi baseline availability.
- Timestamp UTC là giờ collector nhận sự kiện, không phải phép đo chính xác
  thời điểm mất điện. Nếu collector đang tắt lúc broker phát LWT, retained
  offline sau đó chỉ cho biết tình trạng cuối; không thể dựng lại giờ mất
  điện từ payload raw không có timestamp/event_id.
- App snapshot đọc `system/availability` thành loại availability_changed,
  không biến thành tắt nguồn hoặc ngã. Các log này hiển thị tối đa 4 dòng để
  đọc được phần chưa xác nhận nguồn, giữ thứ tự thời gian và ID server.
- Khi API đã cấu hình, app nhận LWT live rồi yêu cầu sync để lấy hàng DB;
  không thêm một ID cục bộ thứ hai cho cùng sự kiện. Khi tắt API, app chỉ
  ghi thay đổi live quan sát được, không tạo log từ retained hoặc từ việc
  riêng điện thoại mất broker.
- Khi app mở lại, lịch sử API chỉ bổ sung log, không ghi đè trạng thái nguồn
  hiện tại. Trạng thái hiện tại vẫn do retained MQTT xác nhận.
- Phần này bổ sung lịch sử, không tự thêm push FCM khi mất nguồn. Để có push
  lúc app đóng, bridge cần gửi FCM riêng; client đã hiểu typed data
  `type=availability_changed`, `online="false"` cùng event_id/device_id/
  occurred_at và không phát thông điệp té ngã cho sự kiện đó.

## Thử nghiệm sau khi cập nhật EC2

1. Giữ broker/collector hoạt động, cắm ESP và chờ app online/power=1.
2. Bấm tắt trên app: có SYSTEM_OFF, ESP vẫn online; bấm bật lại.
3. Đóng app, rút nguồn ESP hoặc ngắt điện đầu cấp trong khi cáp còn cắm.
4. Chờ broker phát LWT. DB/API phải có topic system/availability, payload
   offline. Mở app, Đồng bộ lại: có log chưa xác nhận nguồn cấp.
5. Cấp điện lại: có online, app nhận lại power/radar. Mở app/sync lại nhiều
   lần không được tăng số hàng chỉ do replay retained.
6. Ngắt riêng Internet điện thoại: không tự ghi thiết bị mất nguồn.

Không kiểm chứng mất điện/DB thật bằng các tests mock. Chạy kiểm thử helper:

```sh
python -m unittest discover -s docs/examples -p 'test_*.py' -v
```
