# Sửa bridge EC2 đang ghi lịch sử nguồn

Đã kiểm tra API ngày 31/10/2026: trả HTTP 200, 15 bản ghi. Ví dụ `log_15`
có topic `system/power`, payload `1`, nhưng event_type `SYSTEM_OFF`.
Trong đoạn bridge được cung cấp, biểu thức `payload == "ON"` là nguyên nhân:
publisher hiện dùng `1`/`0`. Bridge cũng chưa phân biệt retained snapshot với
sự kiện mới và chưa bỏ các lần publish lại cùng trạng thái.

## Thay phần ghi MQTT trên EC2

File `examples/ec2_mqtt_history.py` là helper đã có kiểm thử, **chưa được cài
trên EC2**. Chép nó cạnh file Python bridge hiện tại, rồi thay handler bằng:

```python
from pathlib import Path
from ec2_mqtt_history import record_mqtt_message

# Phải trỏ tới ĐÚNG database mà API hiện dùng; kiểm tra đường dẫn trước khi đổi.
DB_PATH = Path(__file__).resolve().with_name("iot_logs.db")

def on_message(client, userdata, msg):
    try:
        record_mqtt_message(
            str(DB_PATH), msg.topic, msg.payload.decode("utf-8"), msg.retain
        )
    except Exception:
        # Thay bằng logger đang dùng trên server, không để lỗi giết MQTT loop.
        import logging
        logging.exception("Cannot persist MQTT event")
```

Giữ phần MQTT/FCM, xác thực và khởi chạy FastAPI hiện tại. API phải mở cùng
`DB_PATH`, tránh SQLite tạo nhầm DB mới do thư mục làm việc khác. Chỉ chạy
**một** MQTT collector: không dùng nhiều uvicorn worker hoặc reload khi
collector vẫn được khởi tạo ở cấp module, nếu không mỗi worker ghi một bản.

Helper chấp nhận `1/0`, `ON/OFF`, `true/false`, chuẩn hóa thành `1/0`.
Retained power/network chỉ cập nhật trạng thái nền trong bảng mqtt_last_state,
không ghi một sự kiện bật/tắt mới. Hai bản tin live liên tiếp cùng nguồn
không tạo hai chuyển trạng thái. Bản tin ngã live không bị gộp theo thời gian.
Sự kiện ghi thời gian UTC có mili giây và hậu tố Z. Đây là **giờ bridge nhận**,
chưa phải giờ phát hiện tại Pi nếu chưa có timestamp trong payload.

Nếu có lệnh bật/tắt xảy ra khi collector ngắt kết nối, retained chỉ xác nhận
trạng thái cuối; không thể dựng lại mọi thao tác đã mất. Cần event_id,
occurred_at, publisher retry và DB UNIQUE(event_id) cho lịch sử đầy đủ hơn.

## Dữ liệu đã ghi sai

App mới đọc topic/payload để hiển thị đúng, giữ ID và timestamp; tải lại cùng
ID sẽ sửa cả bản đang hiển thị và bản lưu cục bộ. Không cần xóa dữ liệu app.

Muốn sửa event_type cũ trong SQLite, trước hết sao lưu DB bằng SQLite backup
(đúng đường dẫn DB), sau đó mới chạy câu lệnh sau trong transaction:

```sql
UPDATE logs
SET event_type = CASE
  WHEN UPPER(TRIM(payload)) IN ('1', 'ON', 'TRUE') THEN 'SYSTEM_ON'
  WHEN UPPER(TRIM(payload)) IN ('0', 'OFF', 'FALSE') THEN 'SYSTEM_OFF'
END
WHERE topic = 'system/power'
  AND UPPER(TRIM(payload)) IN ('1', 'ON', 'TRUE', '0', 'OFF', 'FALSE');
```

Không tự xóa các hàng cũ hoặc đổi thời gian: DB cũ không lưu cờ retained/
event_id, nên không thể xác định chắc mọi hàng nào là phát lại. Các hàng nguồn
trùng cũ vẫn có thể hiện; sửa collector ngăn tạo thêm hàng trùng mới.

## Endpoint hiện tại và thứ tự

- API hiện chỉ có `limit`, không có cursor/offset; app lấy 50 hàng mới nhất
  mỗi lần và giữ những hàng đã tải trước đó. Nếu bỏ lỡ hơn 50 sự kiện giữa hai
  lần sync, API cần thêm phân trang để truy hồi đầy đủ. `total_records` trong
  code được gửi chỉ là len(data), không phải tổng số hàng trong DB.
- `device_id` trong code được gửi chỉ được phản chiếu ra response; SQL chưa
  lọc thiết bị. Với hệ thống hiện có một Pi, server nên chỉ chấp nhận ID Pi
  đó; trước khi dùng nhiều Pi cần cột device_id và WHERE tương ứng.
- Giữ ID tăng dần, không tạo lại log_N cho bản ghi khác khi reset DB; app
  dùng ID để cập nhật/loại trùng và lưu dấu xóa cục bộ.
- `ORDER BY id DESC` là thứ tự nhận ở bridge. App sắp xếp theo timestamp giảm
  dần, rồi ID số giảm dần khi cùng giây. App chuyển UTC sang giờ thiết bị khi
  hiển thị; `16:36:23Z` tương ứng `23:36:23` ở Việt Nam. Không cộng thêm 7 giờ
  vào giá trị DB rồi vẫn giữ Z.
- Server hiện trả các lần cập nhật trạng thái, chưa thể chứng minh bật/tắt
  vật lý chỉ từ kết nối mạng hoặc MQTT retained.

## Kiểm tra sau khi thay bridge và restart dịch vụ hiện có

1. Subscribe retained: nguồn hiện đúng, không có hàng lịch sử mới.
2. Bật rồi tắt thực sự: DB thêm đúng SYSTEM_ON/1, SYSTEM_OFF/0 theo thứ tự.
3. Gửi lại cùng trạng thái: không thêm chuyển trạng thái mới.
4. Restart bridge: nhận retained không tạo sự kiện giả.
5. Mở app / Đồng bộ lại: sửa nhãn cũ, không tăng số dòng vì sync lại.
6. Hai cảnh báo ngã live khác nhau vẫn được ghi cả hai.

Chạy kiểm thử helper (không gọi EC2, không sửa DB thật):

```sh
python -m unittest discover -s docs/examples -p 'test_*.py' -v
```
