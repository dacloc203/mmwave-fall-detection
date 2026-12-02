# Cảnh báo té ngã nhắc lại đến khi xác nhận

Cập nhật 17/11/2026. Cần phối hợp **app mới + bridge EC2 mới + bản tin xác nhận từ nút phần cứng** để có đủ chức năng. Bản này bổ sung thông báo do Android hiển thị khi app ở nền/đã vuốt khỏi đa nhiệm; bridge cần được cập nhật trên EC2 và firmware cần bổ sung theo mục 6.

## 1. Hành vi

- Nhận một sự kiện `radar/fall_alert = 1`: bridge mở một cảnh báo có `alert_id` riêng, lưu SQLite và gửi lần nhắc đầu ngay.
- Khi chưa xác nhận, bridge phát một lần nhắc mới mỗi **5 giây** qua MQTT và FCM. App dùng cùng một mục thông báo cho cảnh báo đó; lần nhắc mới có thể phát tiếng/rung lại theo cài đặt Android.
- Bấm **ĐÃ HIỂU & XÁC NHẬN**: điện thoại lưu xác nhận, đóng hộp thoại, xóa thông báo và gửi xác nhận tới bridge. Bridge ngừng nhắc và gửi lệnh `dismiss` tắt còi theo giao thức phần cứng hiện có.
- Nút ngắt còi phần cứng: tắt relay tại chỗ và gửi `device/alert_ack` kèm đúng mã cảnh báo. Bridge ngừng nhắc trên tất cả điện thoại và đồng bộ trạng thái đã xác nhận.
- Bấm vào thông báo chỉ mở app và hiện hộp thoại; **không được xem là xác nhận**. Hộp thoại nằm ngoài các trang điều hướng nên xuất hiện cả khi app đang ở trang nhật ký/cài đặt. Nút Back Android và vuốt bỏ thông báo cũng không xác nhận cảnh báo.
- Cảnh báo chưa xác nhận được lưu trên điện thoại và trong SQLite của bridge. Mở lại app/khởi động lại bridge vẫn khôi phục được.
- Thông báo hoặc xác nhận cũ đến trễ không được bật lại/tắt nhầm một cảnh báo mới: app và bridge kiểm tra `alert_id` và `revision`.

Nhịp 5 giây là **nhịp phát trên máy chủ khi dịch vụ và mạng hoạt động bình thường**. FCM, Doze, giới hạn thông báo lặp/âm thanh của Android, quyền thông báo, Do Not Disturb và nhà sản xuất điện thoại có thể làm thông báo trễ hoặc giảm tiếng/rung. Không thể bảo đảm hệ điều hành đánh thức app đúng từng 5 giây. Force-stop trong Cài đặt Android chặn nhận nền cho đến khi mở lại app. iOS hạn chế background push mạnh hơn; bản này chủ yếu phục vụ APK Android.

Cài đặt “Thông báo đẩy” tắt sẽ hủy đăng ký FCM topic `fall_alerts` và xóa thông báo. App mở vẫn thấy hộp thoại từ MQTT. Việc hủy đăng ký cần kết nối mạng; bản tin đã gửi trước đó có thể được Android hiển thị trước khi JS có thể xóa. Tắt quyền thông báo trong Android chặn hiển thị ngay tại hệ điều hành.

## 2. Phân chia trách nhiệm

```text
Pi/ESP32: radar/fall_alert = 1 (không retain)
        ↓
Mosquitto trên EC2
        ├── collector hiện có → logs / FastAPI → Nhật ký hoạt động
        └── ec2_fall_alert_bridge.py
              ├── SQLite fall_alerts.db: trạng thái cảnh báo chưa xác nhận
              ├── system/alert_state (retained): khôi phục/đồng bộ trạng thái
              ├── system/alert_reminder (không retained): mỗi 5 giây
              └── FCM topic fall_alerts: cùng mã và số lần nhắc

App xác nhận → app/control/alert_ack ──┐
Nút phần cứng → device/alert_ack ─────┴→ bridge đóng cảnh báo
                                             ├── trạng thái retained active=false
                                             └── FCM FALL_RESOLVED để xóa thông báo nền
```

Bridge **không publish lại `radar/fall_alert` mỗi 5 giây**, nên không tạo thêm dòng té ngã trong collector cho mỗi lần nhắc. Khi app mở, cùng ID/sequence qua MQTT và FCM được loại trùng. Khi app ở nền, MQTT chỉ đồng bộ trạng thái, FCM để Android hiển thị; JS nếu được chạy sẽ lưu sequence và xóa mục Notifee cũ. Hai đường truyền vẫn có thể trùng thoáng qua đúng lúc chuyển foreground/background. Nhiều tín hiệu té ngã khi cảnh báo hiện tại chưa xác nhận tiếp tục thuộc cùng một cảnh báo; collector vẫn ghi những tín hiệu gốc theo cách hiện có. Sau khi xác nhận, tín hiệu té ngã mới tạo ID mới.

Nếu bridge tạm ngừng, bản tin té ngã MQTT trực tiếp vẫn mở cảnh báo trong app đang kết nối. Việc nhắc liên tục khi app đóng cần bridge hoạt động.

Khi app chỉ mới nhận raw `1` mà chưa nhận được mã cảnh báo từ bridge mới, nút xác nhận sẽ báo đang chờ đồng bộ mã. Sau khi có ID, có thể xác nhận bình thường và lưu chờ gửi khi mất mạng. App không gắn một xác nhận chưa có ID với cảnh báo bất kỳ xuất hiện sau đó; raw `1` không chứa đủ thông tin để làm việc đó an toàn. Khi bridge chưa được nâng cấp lần nào, app vẫn hỗ trợ cách tắt cảnh báo đơn lẻ của bridge cũ.

## 3. Topic và payload

Giữ nguyên broker app `15.134.228.181:9001` qua WebSocket, phần cứng TCP `:1883`, FCM topic `fall_alerts`. Bridge chạy trên EC2 kết nối `localhost:1883`; không cần mở cổng mới. API lịch sử và token hiện có không tham gia xác nhận cảnh báo.

| Topic | Bên gửi | QoS / Retain | Ý nghĩa |
|---|---|---|---|
| `radar/fall_alert` | Phần cứng | Giữ như hiện tại / Không | Payload raw `1`, sự kiện ngã mới |
| `system/alert_state` | Bridge | 1 / Có | JSON trạng thái mới nhất |
| `system/alert_reminder` | Bridge | 0 / Không | JSON trạng thái active kèm `reminder_seq`, mỗi 5 giây |
| `app/control/alert_ack` | App | 1 / Không | Xác nhận đúng ID và revision |
| `device/alert_ack` | Phần cứng | Nên dùng 1 nếu thư viện hỗ trợ / Không | Nút nhấn nhả đã ngắt còi |
| `app/control/alert` | Bridge khi app xác nhận | 1 / Không | Raw `dismiss`, tương thích lệnh tắt còi đang có |

Trạng thái đang cảnh báo, ví dụ:

```json
{
  "version": 1,
  "device_id": "pi-01",
  "alert_id": "96002de5-705a-4f7c-9bc6-3635e8fb4c51",
  "active": true,
  "revision": 1,
  "occurred_at": "2026-11-12T01:00:00.000Z",
  "updated_at": "2026-11-12T01:00:00.000Z"
}
```

Mỗi lần nhắc thêm `"reminder_seq": 1`, rồi `2`, `3`... Giữ nguyên ID/revision khi chỉ nhắc lại. Khi đóng cảnh báo: `active=false`, giữ ID, tăng revision lên 2. Sự kiện mới kế tiếp có ID mới, revision 3. Bản đầu tiên khi chưa từng có cảnh báo là `alert_id=null`, `active=false`, `revision=0`, `occurred_at=null`.

Payload xác nhận từ app hoặc phần cứng:

```json
{
  "version": 1,
  "device_id": "pi-01",
  "alert_id": "96002de5-705a-4f7c-9bc6-3635e8fb4c51",
  "revision": 1
}
```

Lấy ID/revision từ trạng thái thực tế; không dùng cố định giá trị ví dụ. Bridge chỉ nhận nếu đúng cảnh báo đang mở. Không retain lệnh xác nhận. Không dùng `system/power=0` hay `system/availability=offline` làm xác nhận: việc tắt giám sát/mất mạng không chứng minh người giám hộ đã kiểm tra cảnh báo.

FCM luôn có `data` với `type=FALL_ALERT` hoặc `FALL_RESOLVED`, cùng các trường ở trên chuyển sang chuỗi. Với cảnh báo đang mở, bridge thêm **`android.notification`** chứa tiêu đề/nội dung, channel `critical_alert`, sound `default`, tag `fall-<device_id>-<alert_id>`, `sticky=true`. Android có thể hiển thị khi tiến trình React Native chưa chạy. Các lần nhắc cùng sự kiện cập nhật cùng tag; bấm thông báo mang theo ID/revision để mở hộp thoại, không xác nhận. Khi app đang mở, Notifee hiển thị thay cho Android và lọc sequence trùng.

Android dùng `priority=high`, TTL **60 giây** cho lần nhắc (bản trước là 10 giây), 24 giờ cho bản tin xóa, collapse key theo thiết bị. Không dùng TTL dài cho cảnh báo đang mở để tránh tích lũy thông báo cũ sau mất mạng. `FALL_RESOLVED` vẫn **data-only**, không tạo một thông báo có tiếng mới. App xóa cả mục Notifee và mục Android theo tag của đúng sự kiện; một bản tin cũ không được xóa cảnh báo mới. APNs giữ luồng background hiện có; thay đổi này dành cho APK Android.

FCM chấp nhận gửi không có nghĩa điện thoại đã nhận. Không thể thu hồi bản tin đã rời server: sau ACK vẫn có thể xuất hiện một thông báo đang trên đường truyền. JS sẽ bỏ/xóa cảnh báo cũ khi được chạy và trạng thái mới được đồng bộ; bridge dừng tạo lần nhắc mới ngay khi xử lý ACK. Nếu Android không chạy xử lý nền, bản tin xóa cũng có thể phải chờ đến lúc mở app. Những giới hạn này cũng áp dụng khi người dùng xác nhận offline hoặc bấm nút phần cứng lúc mất mạng.

## 4. Cài bridge trên EC2

File cần dùng:

- [ec2_fall_alert_bridge.py](examples/ec2_fall_alert_bridge.py)
- [requirements-fall-alert-bridge.txt](examples/requirements-fall-alert-bridge.txt)
- [Mẫu service](examples/fall-alert-bridge.service.example)

Bridge mới **thay tiến trình Python MQTT → Firebase cũ** bạn đã gửi trước đây. Tiến trình FastAPI/collector lưu `iot_logs.db` tiếp tục chạy riêng. Cài app mới trước khi chuyển bridge, vì app cũ không hiểu `FALL_RESOLVED`.

Ví dụ triển khai bằng tài khoản `ubuntu`; thay đường dẫn/tài khoản theo máy EC2 của bạn:

```bash
mkdir -p ~/fall-alerts
cd ~/fall-alerts
python3 -m venv .venv
```

Chép ba file ở trên vào thư mục này. Đặt Firebase service-account key hiện có vào `~/fall-alerts/firebase_key.json`, hoặc giữ vị trí cũ và truyền đường dẫn thật bằng `--firebase-key`. Key này là file server, không phải `google-services.json` của Android; giữ ngoài Git.

```bash
.venv/bin/python -m pip install -r requirements-fall-alert-bridge.txt
.venv/bin/python ec2_fall_alert_bridge.py \
  --database ./fall_alerts.db \
  --firebase-key ./firebase_key.json
```

Dừng tiến trình/service FCM bridge cũ bằng đúng tên đang dùng trước khi chạy bridge mới để tránh gửi thông báo hai lần. File này dùng Paho Python 2.1 và callback API v2; không dùng callback chữ ký v1 của script cũ.

Sau khi thử thủ công thành công, Ctrl+C và sửa User/WorkingDirectory/ExecStart trong `fall-alert-bridge.service.example`, rồi:

```bash
sudo install -m 644 fall-alert-bridge.service.example /etc/systemd/system/fall-alert-bridge.service
sudo systemctl daemon-reload
sudo systemctl enable --now fall-alert-bridge.service
journalctl -u fall-alert-bridge -f
```

Không chạy song song bản thủ công và service. Bridge khóa file database để ngăn hai tiến trình dùng chung cùng DB. Dùng một bridge cho các topic chung này; hai database khác nhau vẫn có thể gây xung đột trạng thái nếu chạy hai bridge.

`fall_alerts.db` là database **riêng** với bảng `current_alert`; không thay cấu trúc `logs`/API hiện có. Giữ database này bền vững và sao lưu cùng dữ liệu ứng dụng. Không xóa hoặc khôi phục về bản cũ tùy tiện: revision phải tăng liên tục để điện thoại phân biệt trạng thái cũ và mới. Sau restart, cảnh báo chưa xác nhận được nhắc lại ngay, số thứ tự tiếp tục tăng. Bản tin xóa thông báo bị lỗi gửi FCM cũng được thử lại.

Tùy chọn: `--device-id pi-01`, `--fcm-topic fall_alerts`, `--broker localhost`, `--port 1883`. Nếu broker có tài khoản, dùng biến môi trường `MQTT_USERNAME`/`MQTT_PASSWORD`. Thiết kế topic và FCM hiện vẫn là một hệ thống/thiết bị chung; nhiều tài khoản độc lập cần bổ sung topic/ACL và định tuyến FCM riêng.

### Cập nhật bridge đang chạy từ bản 12/11

Không chỉ sửa file rồi để tiến trình cũ tiếp tục chạy: Python cần được khởi động lại. Giữ **đúng đường dẫn database hiện đang dùng**, Firebase key và tài khoản service. Không thay file collector FastAPI. Nếu dùng tên service khác, thay `fall-alert-bridge` dưới đây bằng tên thật:

```bash
sudo systemctl cat fall-alert-bridge
```

Đọc `ExecStart` và `WorkingDirectory` để xác định file Python, interpreter và `--database`. Nếu không có `--database`, DB nằm trong WorkingDirectory. Sau đó dừng service, sao lưu script và DB, thay toàn bộ nội dung **file bridge** bằng bản mới. Ví dụ khi dùng đúng đường dẫn mẫu ở trên:

```bash
sudo systemctl stop fall-alert-bridge
cd /home/ubuntu/fall-alerts
cp ec2_fall_alert_bridge.py ec2_fall_alert_bridge.py.bak
.venv/bin/python -c "import sqlite3; a=sqlite3.connect('fall_alerts.db'); b=sqlite3.connect('fall_alerts.backup.db'); a.backup(b); b.close(); a.close()"
# Chép đè ec2_fall_alert_bridge.py bằng bản mới tại đây.
.venv/bin/python -m pip install -r requirements-fall-alert-bridge.txt
.venv/bin/python -m py_compile ec2_fall_alert_bridge.py
sudo systemctl restart fall-alert-bridge
sudo systemctl status fall-alert-bridge --no-pager
journalctl -u fall-alert-bridge -n 80 --no-pager
```

Chỉ cần `daemon-reload` nếu đã sửa file `.service`. Không xóa DB, không chạy thêm một bản bridge thủ công song song. Kiểm tra không để `--dry-run` trong ExecStart của service thật.

### Chẩn đoán app mở có nhắc nhưng app đóng không nhận

App mở nhận mỗi 5 giây có thể chỉ do **MQTT**, chưa chứng minh FCM hoạt động. Theo dõi `journalctl -u fall-alert-bridge -f` trong lúc thử một sự kiện:

- `Starting bridge ... database=... fcm_topic=fall_alerts`: xác nhận chạy đúng bản, DB và topic.
- `MQTT subscriptions ready`: broker chấp nhận đăng ký.
- `New fall alert ...` rồi `FCM accepted type=FALL_ALERT ... seq=1`, `seq=2`... cách khoảng 5 giây: Firebase đã chấp nhận các lần gửi. Đây chưa phải biên nhận của điện thoại.
- `FCM failed` kèm traceback: xử lý lỗi Firebase key, quyền, project hoặc kết nối HTTPS ra ngoài EC2 theo lỗi cụ thể. Không gửi nội dung key khi chia sẻ log.
- Chỉ có `DRY RUN FCM`: service đang chạy chế độ thử, không gửi Firebase thật.
- `Alert ... acknowledged by app/hardware` rồi `FALL_RESOLVED`: các lần gửi active phải dừng.

Nếu FCM accepted đều nhưng điện thoại vẫn không hiện: kiểm tra app đã mở ít nhất một lần sau cài đặt, đăng ký đúng `fall_alerts`, cùng Firebase project với key trên server, quyền thông báo/channel và kết nối Internet. Test bằng vuốt khỏi đa nhiệm, không dùng “Buộc dừng”. Nếu nhật ký JS báo `Conflicting alert revision` hoặc luôn bỏ qua revision thấp sau khi thay bridge, kiểm tra đã vô tình đổi/xóa/khôi phục DB cũ hay chưa; không khắc phục bằng cách bỏ kiểm tra revision trong app.

## 5. Cập nhật app và thử

Pull nhánh `updateApp`, build/cài APK mới như quy trình đang dùng. Bản APK đã upload trước thay đổi này chưa có tính năng mới; cần build lại.

Các phép thử sau sẽ gửi cảnh báo thật tới những điện thoại đang đăng ký topic `fall_alerts`:

1. Mở app, publish `radar/fall_alert` với raw `1`, Retain OFF. Hộp thoại hiện; mỗi khoảng 5 giây nhận lần nhắc mới.
2. Bấm xác nhận: hộp thoại đóng, thông báo biến mất, bridge publish trạng thái inactive và gửi `dismiss` cho phần cứng. Chờ hơn 10 giây để kiểm tra không có lần nhắc mới.
3. Tạo cảnh báo mới, đưa app xuống nền. Bấm vào thông báo: mở app và **vẫn thấy hộp thoại**. Chỉ bấm nút xác nhận mới kết thúc.
4. Xác nhận hết cảnh báo trước, vuốt bỏ app khỏi danh sách gần đây **trước khi** gửi raw `1` mới. Chờ 20–30 giây: kiểm tra các log FCM seq liên tục và thông báo trên điện thoại thật. Bấm thông báo phải mở hộp thoại, bấm xác nhận mới dừng nhắc. Lặp lại khi màn hình khóa. Đây khác với Force-stop trong Cài đặt Android.
5. Xác nhận khi điện thoại mất mạng: điện thoại dừng nhắc tại chỗ và hiện dòng chờ gửi. Khi MQTT trở lại, xác nhận đúng ID được gửi lại. Các điện thoại khác/server chỉ dừng sau khi nhận được xác nhận.
6. Sau khi bổ sung firmware theo mục 6: tạo cảnh báo, nhấn rồi nhả nút ngắt còi; app và server phải cùng chuyển về đã xác nhận.
7. Tạo cảnh báo mới sau khi cảnh báo trước đã đóng: phải có ID mới và nhắc lại bình thường. Gửi lại ACK cũ bằng MQTT Explorer phải không tắt cảnh báo mới.

Để thử luồng nút phần cứng trước khi sửa firmware, dùng MQTT Explorer đọc JSON `system/alert_state`, lấy đúng `alert_id`, `revision`, rồi publish JSON xác nhận lên `device/alert_ack`, Retain OFF. Cách này mô phỏng tín hiệu xác nhận; nó không tự thao tác relay thật.

## 6. Hướng sửa firmware Pi/ESP32

Firmware hiện tại chỉ đổi biến `alarmOn`/`signalEnabled` khi nhả nút. Broker không biết người dùng đã tắt còi, vì vậy cần bổ sung các bước dưới đây. Tài liệu này mô tả điểm tích hợp; chưa thay firmware bạn đang chạy.

1. **Subscribe `system/alert_state`** và đọc JSON phiên bản 1, đúng `device_id=pi-01`. Lưu `alert_id`, `revision`, `active` mới nhất; bỏ qua revision cũ. Đây là dữ liệu xác nhận, khác lệnh nguồn/radar.
2. **Giữ tắt còi ngay tại chỗ** khi nút nhấn nhả hoàn tất chống dội. Với Pi 4B của bạn: nút BCM16, relay BCM23; tiếp tục xử lý nút/GPIO độc lập với thread mạng.
3. Nếu cảnh báo đang mở đã có ID, đưa một bản tin xác nhận chứa ID/revision đó vào hàng đợi MQTT và publish `device/alert_ack`. Không publish từ interrupt hoặc thread GPIO nếu chương trình đã quy định MQTT chỉ có một thread sở hữu client.
4. Nếu mất mạng, giữ xác nhận chờ gửi, kèm ID của đúng cảnh báo vừa tắt. Chỉ xóa bản tin chờ khi đã nhận trạng thái tương ứng `active=false` hoặc trạng thái mới hơn chứng minh cảnh báo cũ đã đóng. Có thể lưu bền vững nếu cần giữ qua mất điện.
5. Nếu nhả nút quá sớm, trước khi nhận được ID của lần ngã vừa gửi, giữ dấu xác nhận chờ gắn với **lần ngã đó**. Khi nhận trạng thái của lần ngã ấy thì gửi ACK. Đừng lấy ID bất kỳ của một cảnh báo mới sau này để gửi lại ACK cũ.
6. Khi app xác nhận, bridge vẫn gửi raw `app/control/alert = dismiss` để tương thích firmware cũ. Firmware đã nâng cấp nên dùng trạng thái `active=false` theo đúng ID để tắt còi, kể cả sau reconnect, và bỏ qua `dismiss` không có ID khi đã dùng giao thức mới. Như vậy lệnh legacy bị trễ không tắt nhầm một lần ngã mới. Giữ chế độ xử lý `dismiss` cũ chỉ khi firmware chưa đồng bộ giao thức cảnh báo mới.

Mã giả cho nhánh nút:

```text
khi nut_tat_coi_da_nha:
    alarm_on = false
    cap_nhat_relay_ngay()
    neu da_biet_ID_cua_canh_bao_dang_xu_ly:
        dua_ACK(ID, revision, device_id) vao hang_doi_MQTT
    nguoc_lai:
        danh_dau_lan_nga_nay_da_duoc_xac_nhan_de_gui_sau
```

Với ESP32/PubSubClient: `system/alert_state` dài hơn lệnh 32 byte hiện tại. Cần xử lý topic JSON trước giới hạn 32 byte của các lệnh cũ và tăng buffer MQTT phù hợp, ví dụ `client.setBufferSize(1024)`. PubSubClient phổ biến chỉ publish QoS 0: vẫn dùng hàng đợi thử lại và chờ trạng thái server xác nhận, không coi `publish()` trả true là server đã xử lý ACK. Với Python/Paho trên Pi, có thể publish QoS 1, nhưng vẫn nên đợi trạng thái phản hồi để xác nhận ở tầng ứng dụng.

Giao thức raw `radar/fall_alert=1` không có ID phía phần cứng. Để xử lý thật chặt các lần ngã rất sát nhau trong lúc offline, giai đoạn triển khai radar thực tế nên thêm `device_event_id` cho mỗi sự kiện và thống nhất với bridge; bản nâng cấp này giữ payload raw hiện có để tương thích app/collector của bạn.

Khi phần cứng hoàn toàn mất mạng, nút vẫn tắt còi cục bộ nhưng chưa thể làm điện thoại ngừng nhắc ngay; ACK sẽ đến server khi đường truyền phục hồi. Wi-Fi/4G dự phòng giúp giảm khoảng gián đoạn đó.

## 7. Kiểm chứng và giới hạn triển khai

App có kiểm tra tự động cho lưu/khôi phục cảnh báo, nhắc nhiều lần không nhân bản log, trùng MQTT/FCM, nhấn thông báo mở app, xác nhận offline, thông báo cũ, xác nhận lỗi lưu trữ và cấu hình tắt thông báo.

Bridge có kiểm tra nhịp 5 giây, ACK app/phần cứng, ACK cũ/sai thiết bị, restart SQLite, retry bản tin đã xác nhận, payload Android notification+data và việc gửi FCM chậm không chặn nhận nút tắt còi. App kiểm tra thêm khôi phục từ notification do Firebase hiển thị, xóa theo tag và không tạo bản Notifee trùng khi nhận nền.

```bash
# Trong mobile_app/FallDetectApp
npm test -- --runInBand
npx tsc --noEmit
python3 -m unittest discover -s docs/examples -p 'test_ec2_fall_alert_bridge.py' -v
```

Các test không gọi EC2/FCM thật. Chưa build/cài APK mới hoặc triển khai bridge lên EC2 trong môi trường này; cần thử nền/đóng app trên điện thoại Android và kiểm tra firmware sau khi tích hợp nút ACK.
