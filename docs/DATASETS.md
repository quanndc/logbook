# Datasets — tham chiếu

Ghi lại các bộ dữ liệu đang dùng: nguồn, dung lượng, số dòng, mô tả. Số liệu docs/size lấy trực tiếp từ Elasticsearch đang chạy (primary shard, 1 node, no replica). Cập nhật: 2026-10-06.

> **Nguồn sự thật = Elasticsearch.** Các CSV thô của CERT r4.2 (15 GB) đã nạp hết vào ES và **đã xóa khỏi đĩa** để lấy chỗ. Cần nạp lại thì tải lại từ figshare (xem cuối file). Folder `data/raw/answers/` (ground truth, 7.5 MB) và `data/raw/system_health/` được **giữ lại**.

---

## 1. CERT r4.2 — Insider Threat Test Dataset (đang dùng)

Dữ liệu hành vi mô phỏng của **1.000 nhân viên**, 02/01/2010 – 17/05/2011. Bản "dense needle" (nhiều insider). Nguồn: CMU SEI, qua CMU KiltHub (figshare), DOI `10.1184/R1/12841247`. License: xem `data/raw/answers/answers/license.txt`.

### Các index trong Elasticsearch

| Index | Nguồn CSV | Docs | Size | Mô tả · các cột chính |
|---|---|---|---|---|
| `insider-logon` | `logon.csv` | 857,237 | 121.7 MB | Đăng nhập/đăng xuất máy. `date, user, pc, activity` (Logon/Logoff) |
| `insider-device` | `device.csv` | 414,436 | 59.5 MB | Cắm/rút USB. `date, user, pc, activity` (Connect/Disconnect) |
| `insider-file` | `file.csv` | 457,945 | 452.9 MB | File chép ra thiết bị ngoài. `date, user, pc, filename, content` |
| `insider-email` | `email.csv` | 2,638,350 | 2.9 GB | Email. `date, user, pc, to/cc/bcc, from, size, attachments, content` |
| `insider-http` | `http.csv` | 10,000,140 | 10.6 GB | Duyệt web. `date, user, pc, url, content` — **cap 10M dòng** (gốc ~28M); tool luôn báo đúng tổng ES-side nên cap chỉ giới hạn dung lượng, không sai số đếm |
| `insider-ldap` | `LDAP/*.csv` (18 snapshot tháng) | 16,743 | 2.6 MB | Hồ sơ nhân sự theo tháng. `employee_name, user_id, email, role, ...` — mỗi dòng gắn tháng snapshot để tra vai trò tại một thời điểm |
| `insider-psychometric` | `psychometric.csv` | 1,000 | 159.4 KB | Điểm tính cách OCEAN mỗi user |
| `insider-answers` | `answers/insiders.csv` (lọc r4.2) | 70 | 16.2 KB | **Ground truth**: 70 insider r4.2 (user + scenario + khoảng thời gian). KHÔNG đưa cho agent |

Mapping: index template tự map field tên `date`/`@timestamp` → kiểu `date`, còn lại → `keyword` + `.text` multi-field. Không viết mapping tay.

### 3 kịch bản insider (answers/scenarios.txt)

| Scenario | Số insider (r4.2) | Hành vi |
|---|---|---|
| 1 | 30 | Bắt đầu làm ngoài giờ + dùng USB + **upload lên wikileaks.org (http)**, rồi nghỉ việc |
| 2 | 30 | **Lướt web tìm việc (http)** + dùng thumb drive tăng vọt để đánh cắp dữ liệu |
| 3 | 10 | Admin bất mãn: tải keylogger + thumb drive + gửi mass email mạo danh sếp |

### Ground truth chi tiết (giữ trên đĩa, chưa vào ES)

`data/raw/answers/answers/` (7.5 MB) — đáp án chính thức mọi phiên bản CERT. Cho r4.2:
- `insiders.csv`: master 70 insider (user, scenario, start, end).
- `r4.2-1/` (30 file), `r4.2-2/` (30), `r4.2-3/` (10): **mỗi insider một file liệt kê chính xác từng sự kiện độc hại** theo thời gian → cho phép chấm ở mức ngày/sự kiện, không chỉ mức user.

---

## 2. Loghub — Linux syslog (đang dùng)

Mẫu syslog hạ tầng cho câu hỏi system-health. Nguồn: Loghub (Zhu et al., ISSRE 2023).

| Index | Nguồn | Docs | Size | Mô tả |
|---|---|---|---|---|
| `infra-syslog` | `system_health/Linux_2k.log` (2.000 dòng) | 2,000 | 189.5 KB | Syslog Linux. `@timestamp, host, process, message, severity` |

File gốc giữ ở `data/raw/system_health/Linux_2k.log`.

---

## 3. Dữ liệu eval (synthetic, không trong ES thường trực)

Seed tạm khi chạy eval rồi dọn: `eval/anomaly_eval.py` (30 scenario, id `ANOMEVAL01-30`), `eval/seed_demo.py` (16 user demo id kiểu CERT). Dùng để kiểm cơ chế từng phương pháp (ca xoay, biên MAD=0, đối chứng âm) — những tình huống CERT thật không có.

---

## 4. Có thể tải thêm (CHƯA tải — thiếu đĩa)

Cùng DOI figshare `10.1184/R1/12841247`. Để generalize kết quả ngoài r4.2:

| Bản | Nén | Insider | Ghi chú |
|---|---|---|---|
| r5.2 | 11.1 GB | 99 | 2.000 user, ~80M sự kiện; thực tế hơn r4.2 |
| r6.2 | 23.8 GB | 5 | Lớn nhất, insider thưa |

Giải nén r5.2 cần ~35 GB. Hiện đĩa trống ~35 GB → cần dọn thêm hoặc stream-ingest thẳng từ `.tar.bz2`. File answers của r5.2/r6.2 **đã có sẵn** trong `data/raw/answers/`.

Link tải trực tiếp (figshare ndownloader): `r5.2.tar.bz2` = files/24849938; `r6.2.tar.bz2` = files/24844280; có `CHECKSUMS-sha256.txt` để verify.
