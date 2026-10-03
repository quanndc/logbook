# CHANGELOG

Nhật ký thay đổi/implement, mới nhất ở trên cùng. Ngắn gọn: *làm gì · file · kết quả*.

---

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
