# Áp dụng và rollback HTTPS cho RoboNose Product trên Pi

Hệ vận hành đã chuyển từ HTTP cổng 8001 sang HTTPS trên LAN. Nhánh `security/pi-basic` nằm trong worktree riêng. Config HTTPS đang dùng nằm tại `pi-security-staging/configs/product.pi.secure.local.json` với quyền 0600, tham chiếu đúng DB/raw/log hiện có và chỉ đổi lớp web. Các lệnh chuyển đổi dưới đây cũng là tài liệu tái lập sau rollback. Với hệ thống hiện đang chạy, dùng các lệnh kiểm tra và xem log để xác nhận trạng thái.

## 1. Chuẩn bị trên laptop

Giữ một phiên SSH hoặc terminal đang hoạt động trên Pi và thử đường quản trị thứ hai, ví dụ phiên SSH độc lập hoặc bàn phím/màn hình của Pi. Kiểm tra IP LAN còn là `192.168.50.142` và cổng 443 chưa do phần mềm khác sử dụng. Hoàn tất lượt thu, đóng phiên hardware và xác nhận bơm/van an toàn. Việc tạo backup từ DB thật chỉ diễn ra ở cửa sổ chuyển đổi này, sau khi backend cũ đã nhả lease.

Tải **chỉ** chứng thư CA công khai từ Pi về laptop:

```bash
scp pi@192.168.50.142:/home/pi/PBL6/PBL6_web/pi-release/ROBONOSE_PRODUCT_PI4_BOOKWORM_ARM64_20261218/runtime/product/security-proxy/robonose-lan-root.crt .
openssl x509 -in robonose-lan-root.crt -noout -fingerprint -sha256
```

Đối chiếu SHA-256 `E9:1C:C5:1B:DD:1E:01:6E:E9:E1:79:DE:C7:A1:5C:7B:43:58:4D:52:83:A1:D7:A2:CE:5F:DA:AA:7D:8C:85:FA` theo phiên SSH đã xác thực. Sau đó import chứng thư root vào kho CA tin cậy trên máy khách được phép. Trên Windows có thể dùng **Manage user certificates → Trusted Root Certification Authorities → Certificates → Import**. Với trình duyệt dùng kho riêng, import vào mục Authorities của trình duyệt. Chỉ chia sẻ file `robonose-lan-root.crt`. Private key CA ở trên Pi với quyền 0600. [Caddy Local HTTPS](https://caddyserver.com/docs/automatic-https#local-https)

## 2. Chuyển đổi sau khi đã xác nhận điều kiện ở trên

Trong terminal quản trị Pi:

```bash
PROD=/home/pi/PBL6/PBL6_web/pi-release/ROBONOSE_PRODUCT_PI4_BOOKWORM_ARM64_20261218
STAGE=/home/pi/PBL6/PBL6_web/pi-security-staging
PROXY="$PROD/runtime/product/security-proxy"

ss -Hltnp '( sport = :443 or sport = :8001 )'
ps -p "$(cat "$PROD/runtime/product/foreground.pid")" -o pid,user,args
```

Chỉ tiếp tục nếu tiến trình giữ 8001 đúng là Product và trạm đã đóng. Nếu backend đang chạy trong terminal, dùng Ctrl+C tại terminal đó. Với bản chạy thủ công có pidfile, xác minh PID và thư mục làm việc trước khi gửi SIGINT:

```bash
old_pid="$(cat "$PROD/runtime/product/foreground.pid")"
if [ "$(readlink "/proc/$old_pid/cwd")" = "$PROD" ] &&
   ps -p "$old_pid" -o args= | grep -Fq "$PROD/.venv-product/bin/python -m product.backend.cli serve"; then
    kill -INT "$old_pid"
fi
ss -Hltnp 'sport = :8001'
```

Đợi cổng 8001 trống. Sau đó chạy backup bằng code đã gia cố quyền file, vẫn dùng config đã chuẩn bị với đường dẫn tuyệt đối tới DB và raw gốc:

```bash
umask 077
cd "$STAGE"
ROBONOSE_PRODUCT_CONFIG="$STAGE/configs/product.pi.secure.local.json" \
    "$PROD/.venv-product/bin/python" -m product.backend.cli backup
```

Chép backup vào nơi lưu trữ được bảo vệ. Tiếp đó, trong terminal backend, chạy:

```bash
cd "$STAGE"
ROBONOSE_PRODUCT_CONFIG="$STAGE/configs/product.pi.secure.local.json" \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONUNBUFFERED=1 \
    "$PROD/.venv-product/bin/python" -m product.backend.cli serve
```

Giữ terminal này mở. Xác minh 8001 chỉ bind `127.0.0.1`, health OK và trạm đóng. Trong terminal quản trị, cài proxy đã kiểm checksum bằng các lệnh dưới. Unit chỉ được chạy thủ công trong lần chuyển đổi đầu tiên.

```bash
sudo install -d -m 0755 /usr/local/libexec /etc/robonose/caddy
sudo install -o root -g root -m 0755 "$PROXY/caddy-2.11.9" /usr/local/libexec/robonose-caddy
sudo install -o root -g root -m 0644 "$STAGE/deploy/pi/security/Caddyfile" /etc/robonose/caddy/Caddyfile
sudo install -o root -g root -m 0644 "$STAGE/deploy/pi/security/robonose-caddy.service" /etc/systemd/system/robonose-caddy.service
sudo systemctl daemon-reload
sudo systemctl start robonose-caddy.service
```

Kiểm trên Pi bằng CA công khai, rồi trên laptop bằng trình duyệt đã tin CA:

```bash
curl --cacert "$PROXY/robonose-lan-root.crt" https://192.168.50.142/api/v1/health
ss -Hltnp '( sport = :443 or sport = :8001 )'
journalctl -u robonose-caddy.service -n 40 --no-pager
```

Từ laptop, mở `https://192.168.50.142`, đăng nhập và kiểm User/Admin, ba trang thu, cookie Secure cùng xác thực CSRF. Thực hiện bước này với trạm đóng. Device start vẫn là thao tác chủ động của người vận hành. API log tại `$PROD/runtime/product/logs/api.log`, proxy log theo journal. Không dùng `curl -k`. Không chấp nhận lỗi chứng thư thay cho việc import CA.

## 3. Rollback từng phần

- **Chuyển HTTPS không thành công.** Khi trạm đóng, dừng proxy bằng `sudo systemctl stop robonose-caddy.service`. Ctrl+C tại terminal backend bảo mật, kiểm 8001 trống. Chạy lại từ `$PROD` bằng `python3 deploy/pi/manage.py serve`. Config HTTP gốc vẫn nằm tại `$PROD/configs/product.pi.local.json`; không cần restore SQLite hoặc khôi phục dữ liệu.
- **Rollback lập trình.** Nhánh `master` của thư mục vận hành giữ baseline `4d9c8ac`. Khởi chạy từ thư mục gốc như trên. Không dùng lệnh reset hoặc xóa worktree có thay đổi của người dùng. Bản này giữ cùng schema SQLite.
- **Rollback quyền file nếu có nhu cầu vận hành được xác nhận.** Bản `runtime/product/security-baseline-4d9c8ac/modes.json` ghi mode trước khi siết. Đứng tại thư mục `$PROD`, dùng đoạn bên dưới để phục hồi đúng các đường đã đổi. Hoàn tác quyền sẽ mở lại một số quyền đọc của Linux.
- **Rollback CA.** Gỡ CA RoboNose đúng fingerprint khỏi kho tin cậy laptop nếu dừng sử dụng HTTPS nội bộ này. Giữ thư mục private của CA trên Pi ngoài Git.
- **SSH/firewall.** Không có thay đổi cần rollback. Nếu cần siết mạng thêm, thực hiện trong cửa sổ riêng sau khi kiểm đường quản trị dự phòng. Việc bật tự khởi động unit cũng thuộc bước vận hành riêng sau nghiệm thu.

```bash
cd "$PROD"
python3 - <<'PY'
import json
import os
from pathlib import Path
root = Path.cwd()
modes = json.loads((root/'runtime/product/security-baseline-4d9c8ac/modes.json').read_text())
for name, mode in modes.items():
    path = root/name
    if path.exists():
        assert path.resolve() == path and path.is_relative_to(root) and path.stat().st_uid == os.geteuid()
        path.chmod(int(mode, 8))
PY
```
