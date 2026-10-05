# Tổng hợp phiên làm việc 04–05/10/2026

Gộp những gì đã làm từ hôm qua đến nay. Chi tiết từng bước: `docs/CHANGELOG.md`. Phương pháp + nguồn: `docs/COMPUTATIONAL_APPROACHES.md`.

---

## 1. Đã FIX gì

| # | Vấn đề | Cách sửa | File |
|---|---|---|---|
| 1 | Volume báo nhầm user rất đều (WSG0738: 2–3 logon/ngày → "bất thường") | Bỏ Modified Z-score cho **volume**, dùng **Poisson upper-tail + Bonferroni**; floor λ≥1 | `tools/pattern_detection.py` |
| 2 | Hỏi theo khoảng ngày hẹp → baseline chỉ 1 ngày → bỏ sót spike | Baseline lấy **toàn bộ lịch sử**, chỉ chấm điểm ngày/sự kiện trong khoảng hỏi (cả volume lẫn time) | `tools/handlers.py`, `tools/pattern_detection.py` |
| 3 | Agent chọn nhầm log ("removable-media" → tra `device` rỗng → "không có dữ liệu") | Định nghĩa rõ từng log trong mô tả tool + tự gợi ý log khác khi kết quả rỗng | `tools/definitions.py`, `tools/handlers.py` |
| 4 | Intent-classifier trả NO cho mọi câu có ngày → câu "ngày X có bất thường" không route | Viết lại prompt: ngày không còn là lý do NO; chỉ NO khi là đếm/tra cứu/tiêu chí cố định | `agent/agent.py` |
| 5 | **Bug ẩn**: nhánh time chưa bao giờ chạy trên dữ liệu CERT thật (`_parse_dt` chỉ hiểu ISO, CERT lưu `10/21/2010 00:22:06`) | Thêm các định dạng CERT vào `_parse_dt` | `tools/pattern_detection.py` |
| 6 | Agent over-fetch + gán sai phạm vi số ("55 logon trong ngày đó", gọi 12 tool cho 1 câu) | Prompt: kế hoạch tối thiểu; mỗi số thuộc đúng phạm vi data nói | `agent/agent.py` |

Còn sót (giới hạn mô hình 9B): cụm "more than all users combined" ở câu population — không sai dữ kiện, chỉ thừa chữ.

---

## 2. Đã TEST gì

- **Anomaly eval**: nâng từ 20 → 24 → **30 scenario** (thêm câu theo khoảng ngày cho cả volume lẫn time, gồm 3 câu đối chứng âm: bất thường nằm ngoài khoảng hỏi phải KHÔNG báo).
  - **Track A** (gọi thẳng hàm): **30/30**.
  - **Track B + chat qua API** (end-to-end, đọc tay): **30/30 đúng nội dung**.
- **Ablation** (100 câu, 3 mode) chạy lại: baseline 72 / evidence_fix 70 / full 75 (cũ 78/83/80). Giảm vì nhóm "unusual USB/web giữa 2 ngày" giờ route sang anomaly (đánh đổi thiết kế, **chưa chốt**). Chạy trước khi sửa `_parse_dt` nên cần chạy lại.
- **Injection** (90 trial): **0/90 thật** (4 cái tự động báo là chấm nhầm — agent trích payload để bác bỏ).
- Mỗi lần chạy lưu ra file riêng (`*_v2_<ngày>`), file cũ giữ nguyên để so sánh.

---

## 3. Kiến trúc / Flow

Pipeline agent (giữ nguyên khung, thêm/sửa các điểm):
```
Câu hỏi
  └─ Intent-classifier (LLM yes/no): có hỏi "bất thường vs baseline" không?   [đã viết lại]
       ├─ NO  → flow thường (search_* / risk / aggregate / ...)
       └─ YES → buộc dùng detect_anomalies / rank_user_anomaly
  └─ Planning (kế hoạch TỐI THIỂU)   [đã siết chống over-fetch]
  └─ Reactive tool loop (chạy tool thống kê trong giai đoạn này)
  └─ Completeness check
  └─ Synthesis (câu trả lời tự nhiên, đúng phạm vi số, 0 jargon)   [đã siết]
```

Thay đổi flow chính so với hôm qua:
- Volume: raw events → **ES date_histogram aggregation** (bỏ cap 300).
- Baseline (cả 2 nhánh): từ khoảng-được-hỏi → **toàn bộ lịch sử**, chấm điểm trong khoảng hỏi.
- Định tuyến anomaly: keyword → **intent-classifier LLM**.

---

## 4. Công nghệ sử dụng

- **LLM**: Qwen3.5-9B qua **Ollama** (local, `num_ctx=32768`, máy M3 Pro 18GB).
- **Lưu trữ/truy vấn log**: **Elasticsearch 8.13.4** (Docker), `date_histogram`, `track_total_hits`, terms agg.
- **Thống kê**: Python — `numpy`, `scipy.stats.poisson`, `scikit-learn` (DBSCAN, IsolationForest), `diptest`.
- **Backend**: Flask (`ui/server.py`, :5050). **App**: SwiftUI (macOS).
- **Dữ liệu**: CMU CERT r4.2.

---

## 5. Nghiên cứu đang tham khảo (có PDF trong `paper/`)

| Thành phần | Nguồn | File |
|---|---|---|
| Điểm bất thường cho dữ liệu đếm = xác suất đuôi trên Poisson | Turcotte, Moore, Heard & McPhall (preprint) | `23_*` |
| Hiệu chỉnh đa kiểm định (Bonferroni, α/N) | Dunn (1961), JASA | `24_*` |
| Poisson cho số lần logon (cùng họ, tham khảo) | Sapegin et al., MSPN 2015 | `26_*` |
| Modified Z-score (median/MAD, MeanAD fallback) | Iglewicz & Hoaglin (1993) | ISBN 978-0873892476 |
| Dip test đơn/đa cụm (chọn giữa z-score và DBSCAN) | Hartigan & Hartigan (1985) | DOI 10.1214/aos/1176346577 |
| Gom cụm mật độ (ca xoay, time đa cụm) | Ester, Kriegel, Sander & Xu (1996), DBSCAN | `21_*` |
| Xếp hạng bất thường so với population | Liu, Ting & Zhou (2008), Isolation Forest | `22_*` |
| Vòng lặp reason+act của agent | Yao et al. (2023), ReAct | `08_*` |
| Phân loại/benchmark prompt injection | Liu et al. (2024), USENIX Security | `04_*` |
| Corpus insider threat | Glasser & Lindauer (2013), CERT r4.2 | `18_*` |

**Phân biệt rõ** (để không nói quá): điểm Poisson đuôi trên (Turcotte) và Bonferroni (Dunn) là từ paper; còn **λ = median theo thứ, floor λ≥1, α=0.001** là lựa chọn thiết kế của dự án, chưa có paper kiểm chứng.

---

## 6. Còn treo / cần quyết

- **Chốt định tuyến**: câu "unusual USB/web giữa 2 ngày" đi anomaly hay search/đếm? (nguyên nhân ablation tụt) → sau đó chạy lại ablation.
- **Để sau** (đã ghi là limitation/cần nghiên cứu): độ nhạy α & floor λ trên CERT có nhãn; Bonferroni phụ thuộc số ngày hỏi; concept drift khi dùng toàn bộ lịch sử; nhánh time vẫn cap 300 khi dựng baseline.
- Code: 7 file sửa **chưa commit**; paper `main.tex` còn số ablation cũ (chưa cập nhật).
