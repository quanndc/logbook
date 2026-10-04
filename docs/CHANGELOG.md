# CHANGELOG

Nhật ký thay đổi/implement, mới nhất ở trên cùng. Ngắn gọn: *làm gì · file · kết quả*.

---

## 2026-10-04 — Volume dùng ES aggregation (bỏ cap 300) + test đa-spike

- **Phát hiện khi test đa-spike (seed thêm spike cho BQW0318)**: (a) cap 300 cắt mất ngày khi user >300
  events; (b) baseline theo-thứ bị "nhiễm" khi ≥50% ngày của 1 thứ là spike (median thứ Ba bị kéo lên 33).
- **Sửa (a)**: volume giờ đếm theo ngày bằng ES `date_histogram` aggregation → thấy HẾT ngày, không cap.
  File: `tools/handlers.py` (`_daily_counts`), `tools/pattern_detection.py` (`analyze_daily_volume_pattern`
  nhận `daily_counts`).
- **(b) là giới hạn thống kê đã biết** (breakdown point 50% của median) — detection vẫn chạy đúng (MAD nhỏ),
  chỉ con số baseline hiển thị bị thổi phồng. Ghi nhận, chưa đổi chiến lược baseline.

## 2026-10-04 — Chuỗi tính 7 bước, không nhảy cóc

- **Vấn đề**: median/MAD hiện ra mà không cho thấy chúng tính từ đâu.
- **Sửa**: computation thành các "Step 1..7" cho thấy từng con số trung gian: dữ liệu thô → danh sách giá trị
  cùng thứ (vd Mondays=[2,3,4,40]) → median → difference → derivation MAD → công thức M → verdict. Áp dụng
  cả time/volume/population. File: `tools/pattern_detection.py`.

## 2026-10-04 — "How it was computed" hiện CHUỖI tính đầy đủ (multi-dòng)

- **Làm gì**: mở rộng phép tính thành breakdown từng dòng với số thật: nguồn dữ liệu (index + N events)
  → cách tính baseline (median theo thứ / giờ thường) → độ lệch (residual/hours) → thước đo (MAD) →
  M-score cụ thể → verdict. Trả qua trường `computation` (list dòng), hiện trong step "How it was computed".
  Ví dụ volume: "Data: 117 events... / median thứ Hai = 4 / 23/03: 40 vs 4 → +36 → M=0.6745×36/0.50=49.2 ⇒ UNUSUAL".
- **File**: `tools/pattern_detection.py` (trường `computation` cho cả 3 phương pháp), `agent/agent.py`.

## 2026-10-04 — "How it was computed" hiện phép tính có SỐ THẬT

- **Vấn đề**: trước chỉ hiện công thức chung → nhìn như agent chỉ đọc kết quả, không thấy phép tính.
- **Sửa**: mỗi kết quả tool giờ kèm "Worked out here" với con số thật cắm vào công thức:
  - Time: `09:44 lệch 11.27h khỏi 22:26 → M = 35.1 (≥ 3.5) → flagged`
  - Volume: `03-23: 40 events vs typical 4 → M = 49.2 → flagged`
  - Population: `[2000,9000,12000,7000] → hạng #1/1014 (top 0.1%)`
- **File**: `tools/pattern_detection.py` (gắn zscore/hours_from_usual vào từng outlier + chuỗi worked).

## 2026-10-04 — Mỗi bước có lý do "Why"

- **Làm gì**: mỗi bước trong timeline thêm dòng "Why:" giải thích tại sao agent làm bước đó (vd vì sao
  route sang tool thống kê, vì sao lập kế hoạch, vì sao gọi đúng tool này, vì sao kiểm tra đủ dữ liệu,
  vì sao tổng hợp riêng).
- **File**: `agent/agent.py` (field `reason` + map `_TOOL_REASON`), `Models.swift`, `ChatMessageRow.swift`.

## 2026-10-04 — Step timeline hiện phương pháp + công thức + factor

- **Làm gì**: mỗi bước gọi tool trong timeline giờ có dòng "How it was computed" — nêu rõ dùng phương pháp
  nào trong 4 (Hartigan Dip Test → Modified Z-score / DBSCAN / Isolation Forest), công thức
  (M = 0.6745·(x−median)/MAD, ngưỡng 3.5...), và các factor dùng để tính (giờ trong ngày / số sự kiện/ngày
  / 4 tín hiệu rủi ro). Risk score hiện công thức trọng số đầy đủ (vd 2×55+3×0+... = 110).
- **Quan trọng**: phần giải thích này chỉ hiện ở "View details"; câu trả lời cuối vẫn tự nhiên, 0 jargon
  (đã loại `method_explanation` khỏi dữ liệu đưa vào synthesis).
- **File**: `tools/pattern_detection.py`, `tools/handlers.py`, `agent/agent.py`.

## 2026-10-03 — UI: timeline các bước A→Z

- **Làm gì**: trong "View details" của mỗi câu trả lời, thêm mục "HOW THE ANSWER WAS PRODUCED" hiển thị
  từng bước pipeline theo thứ tự: hiểu câu hỏi (intent) → lập kế hoạch → từng tool query (args + tóm tắt
  kết quả) → kiểm tra đủ dữ liệu → viết câu trả lời; kèm mục evidence đầy đủ như cũ.
- **Cách**: backend trả thêm list `steps` (agent.py → server /api/ask); UI vẽ timeline có icon/màu theo
  stage. File: `agent/agent.py`, `ui/server.py`, `ios-app/.../Models.swift`, `ChatMessageRow.swift`,
  `AppTheme.swift`.

## 2026-10-03 — Sửa mô tả ca xoay (multimodal) cho đúng

- **Vấn đề**: với người làm ca xoay (2 cụm giờ), summary báo 1 "typical time" vô nghĩa (trung bình 2 ca
  ~15:24) và câu chữ sai ("no signs of rotating shift"). Verdict đúng (không flag) nhưng mô tả sai.
- **Sửa**: nhánh multimodal mô tả "keeps more than one regular schedule (such as rotating shifts)" thay vì
  1 giờ trung bình. File: `tools/pattern_detection.py`.

## 2026-10-03 — Demo test dùng id mờ (chống lộ đáp án)

- **Vấn đề**: tên demo cũ (DEMO_NIGHT_ANOM...) lộ đáp án trong tên → agent có thể đoán, test mất khách quan.
- **Sửa**: đổi sang id kiểu CERT thật (ZQF0417...), không gợi ý gì; answer key để riêng cho người kiểm tra.
- **File**: `eval/seed_demo.py`. (Bộ eval chính `anomaly_eval.py` vốn đã dùng id trung tính ANOMEVAL## nên không bị ảnh hưởng.)

## 2026-10-03 — Câu trả lời tự nhiên, bỏ jargon nội bộ

- **Làm gì**: câu trả lời của agent không còn lộ thuật ngữ kỹ thuật (baseline, dip test, p-value,
  z-score, percentile, "9.25h"...). Chỉ nói plainly + dẫn bằng chứng (ngày, giờ HH:MM, số đếm).
- **Cách**: (1) viết lại `summary` của các tool thống kê cho tự nhiên, giờ dạng HH:MM, jargon chỉ giữ
  trong field debug `per_group`; (2) thêm chỉ dẫn "natural language, no jargon" vào `SYSTEM_PROMPT` và
  `FINAL_ANSWER_INSTRUCTION`.
- **File**: `tools/pattern_detection.py`, `agent/agent.py`.
- **Kết quả**: test DEMO_NIGHT_ANOM → câu trả lời tự nhiên, **0 jargon rò rỉ**.

## 2026-10-03 — Intent-classifier thay keyword router

- **Làm gì**: định tuyến câu hỏi anomaly bằng 1 lời gọi LLM yes/no thay vì khớp từ khóa cứng.
- **Vì sao**: keyword giòn — typo "abnomally" (thiếu chữ r) là lọt → không route → agent bỏ sót anomaly.
- **File**: `agent/agent.py` (`_classify_anomaly_intent`, `_INTENT_CLASSIFIER_PROMPT`).
- **Kết quả**: classifier 6/6 (chịu typo, tiếng Việt, loại đúng câu đếm/scoped). Câu từng fail nay route đúng.
- Chi tiết đầy đủ: `docs/COMPUTATIONAL_APPROACHES.md`.

## 2026-10-03 — Lớp phát hiện anomaly bằng thống kê (4 phương pháp)

- **Làm gì**: thêm `detect_anomalies` + `rank_user_anomaly`, chạy trong giai đoạn 2 (tool loop):
  Hartigan Dip Test → Modified Z-score (MeanAD fallback) / DBSCAN; Isolation Forest cho population.
  Circular stats cho giờ; baseline theo thứ-trong-tuần cho volume.
- **File**: `tools/pattern_detection.py`, `tools/handlers.py`, `tools/definitions.py`, `agent/agent.py`.
- **Kết quả**: eval 20 scenario — Track A (phương pháp) 20/20; Track B (end-to-end) 12/20 + 3 partial.
- Chi tiết + nguồn (DOI/ISBN): `docs/COMPUTATIONAL_APPROACHES.md`, `paper/PAPERS_NOT_DOWNLOADED.md`.

## 2026-10-02/03 — Hạ tầng agent

- `num_ctx` 4096 → 32768 (context bị bỏ quên, Ollama âm thầm cắt) — `agent/agent.py`.
- Quy tắc DATA COVERAGE: lấy đủ data (≤300) trước khi xét pattern — `agent/agent.py`.

## 2026-10-01 — Ablation + injection (bản sạch, English)

- Ablation 100 câu: baseline 78% · evidence_fix 83% · full 80% — `eval/run_eval.py`.
- Injection 5 kiểu tấn công Liu et al., 90 trial: 0% thật — `eval/injection_experiment.py`.
- Chi tiết: `eval/PROGRESS_NOTES.md`.
