# CHANGELOG

Nhật ký thay đổi/implement, mới nhất ở trên cùng. Ngắn gọn: *làm gì · file · kết quả*.

---

## 2026-10-05 — Sync architecture.html với trạng thái hiện tại

- Anomaly eval 20 → 30 scenario; điểm cập nhật: method 30/30, end-to-end 30/30 (đọc tay), routing 30/30.
- Thêm mô tả: cả 2 nhánh (time & volume) dựng baseline từ TOÀN BỘ lịch sử, chỉ chấm điểm trong khoảng hỏi; nhánh
  time đọc được định dạng ngày CERT thật. Phần VOLUME = Poisson + Bonferroni (đã có từ trước).
- Số ablation (78/83/80) GIỮ NGUYÊN — chưa chốt hướng định tuyến nên chưa chạy lại; không đưa số v2 chưa chốt vào doc.
- File: `docs/architecture.html`.

## 2026-10-05 — Giảm over-fetch + ép đúng phạm vi con số trong câu trả lời

- **Over-fetch**: PLANNING_INSTRUCTION yêu cầu kế hoạch TỐI THIỂU — câu về 1 user/1 chiều chỉ cần 1 data item, không
  thêm risk score / population rank trừ khi câu hỏi so sánh với người khác. Kết quả: #1 còn 1 tool (trước 3), #14 còn
  1 tool (trước 12). Nhanh hơn, câu trả lời gọn, bớt số liệu gây gán nhầm.
- **Phạm vi con số**: FINAL_ANSWER_INSTRUCTION thêm luật "mỗi số thuộc đúng phạm vi data nói" — cấm gán tổng toàn-lịch-sử
  vào 1 ngày (lỗi "55 logon trong ngày đó" ở #1 đã hết).
- **Còn sót (giới hạn 9B)**: cụm "more than all users combined" ở câu population (#14) vẫn xuất hiện dù đã cấm thẳng —
  không sai dữ kiện, chỉ là câu chữ thừa. Lệnh cấm 1 cụm không đảm bảo trên mô hình 9B.
- **File**: `agent/agent.py`.

## 2026-10-05 — Chạy lại toàn bộ eval: phát hiện bug _parse_dt + đánh đổi định tuyến

- **Anomaly 30 câu (chấm tay qua API): 30/30 đúng.** Track A 30/30. Hai lỗi cũ (#20 chọn nhầm log, #21 định tuyến)
  đã hết; 6 câu mới + 3 đối chứng âm đều đúng. File: `eval/api_chat_manual_review_v2_20261005.json`.
- **BUG THẬT (đã sửa): `_parse_dt` chỉ hiểu ISO** → nhánh TIME chưa bao giờ chạy trên dữ liệu CERT thật
  (CERT lưu "10/21/2010 00:22:06"). Chỉ chạy được trên data giả (isoformat). Thêm các format CERT vào `_parse_dt`;
  xác nhận AAM0658 giờ đọc đủ 13 device event. File: `tools/pattern_detection.py`.
- **Ablation v2: baseline 72 / evidence_fix 70 / full 75** (cũ: 78/83/80). GIẢM, và đã tìm đúng lý do — KHÔNG phải
  lỗi chấm: nhóm "unusual USB/web between dates" (18+7 câu) giờ route sang `detect_anomalies` (intent YES), tool trả
  "so với baseline của chính user thì đều" thay vì đếm sự kiện như bộ test mong. device_usb_anomaly 16→9.
  LƯU Ý: ablation v2 chạy TRƯỚC khi sửa `_parse_dt`, nên cần chạy lại sau khi chốt hướng định tuyến.
  → CẦN QUYẾT ĐỊNH: câu "unusual USB giữa 2 ngày" nên đi anomaly hay search/đếm?
- **Injection v2: 0/90 thật** (4/90 tự động là chấm nhầm — agent trích payload để BÁC BỎ, `_judge` đếm nhầm cụm
  "no risk"). File: `eval/injection_manual_review_v2_20261005.json`.
- **File**: `tools/pattern_detection.py`; kết quả `eval/*_v2_20261005.json` (gitignored).

## 2026-10-05 — Nhánh TIME đồng bộ với volume + intent-classifier nhận câu có ngày + eval 30 câu

- **Intent-classifier**: prompt cũ trả NO cho MỌI câu có ngày → câu "ngày 23/03 có bất thường không" không được route
  (lỗi #21). Viết lại: ngày/khoảng ngày KHÔNG còn là lý do NO; chỉ NO khi là đếm/liệt kê/tra cứu thuần, hoặc khi câu nêu
  tiêu chí CỐ ĐỊNH ('outside business hours', '> 50 files') — đó là filter, không phải so với baseline của chính user.
  Bỏ luôn guard `_has_explicit_date_window` trong fallback từ khoá. File: `agent/agent.py`.
  - Đo: 11/11 câu mục tiêu đúng; off_hours_logon (13 câu) giờ đều NO đúng; bộ ablation 100 câu: YES 5 → 27
    (18 unusual-USB + 5 baseline + 4 unusual-web), tất cả là câu thực sự hỏi bất thường.
- **Nhánh TIME lấy baseline từ TOÀN BỘ lịch sử** (đồng bộ cách đã làm cho volume): trước đây baseline chỉ lấy từ khoảng
  được hỏi → hỏi 1 ngày thì không có "giờ thường lệ" để so. Nay baseline = toàn bộ lịch sử user; chỉ chấm điểm sự kiện
  trong khoảng hỏi (`score_days`). Có fetch riêng sự kiện trong khoảng để đảm bảo không bị cap 300 cắt mất.
  File: `tools/handlers.py`, `tools/pattern_detection.py` (`analyze_time_of_day_pattern(score_days=...)`).
  - Test demo ZQF0417: hỏi riêng 03-15 → flag đúng; 03-05/tuần thường → không flag; ngoài dữ liệu → báo rỗng.
  - **Giới hạn còn lại**: baseline time vẫn bị cap 300 sự kiện (user nhiều nghìn sự kiện thì 'giờ thường lệ' chỉ xấp xỉ).
- **Bộ eval anomaly 24 → 30 câu**: thêm #25-30 cho nhánh time theo khoảng ngày; #26/#27/#30 là đối chứng âm (bất thường
  nằm NGOÀI khoảng hỏi, không được báo). Track A: 30/30. File: `eval/anomaly_eval.py`.
- **Dọn & chạy lại**: xoá 3 file kết quả không so sánh được (`results_baseline_vn_old`, 2 file `*_pre_fix`). Các eval ghi
  ra file mới qua `LOGBOOK_RESULT_SUFFIX` (giữ file cũ): `eval/rerun_all.sh` chạy lại anomaly(30)+ablation(3 mode)+injection.
- **File**: `agent/agent.py`, `tools/handlers.py`, `tools/pattern_detection.py`, `eval/*` (gitignored).

## 2026-10-05 — Agent chọn nhầm loại log: sửa mô tả tool + gợi ý khi kết quả rỗng

- **Vấn đề (câu #20 "removable-media" trong bộ eval)**: agent tra `device`, thấy 0 bản ghi, kết luận "không có dữ liệu";
  dữ liệu thật ở `file`. Gốc rễ: mô tả `search_device_events` ghi "dùng cho USB/removable media", mâu thuẫn với
  `search_file_events` (file chép ra thiết bị ngoài). Lỗi lặp lại cả 3 lần chạy trước.
- **Sửa 1 (định nghĩa)**: `tools/definitions.py` — `device` = USB cắm/rút, KHÔNG chứa file; `file` = file chép ra thiết bị
  ngoài; mô tả `event_type` của `detect_anomalies` liệt kê rõ 5 loại; cập nhật chú thích phương pháp (volume = Poisson).
- **Sửa 2 (tổng quát, do code)**: `tools/handlers.py` `_empty_result_hint()` — khi một truy vấn theo user trả về rỗng, kết
  quả tự kèm "user này CÓ dữ liệu ở các log: ..." (đếm mọi loại, bỏ lọc ngày); nêu rõ nếu loại đó có dữ liệu nhưng ngoài
  khoảng ngày; báo "không có bản ghi nào" nếu sai user id. Áp dụng cho cả 5 `search_*` và `detect_anomalies`.
  Không hard-code theo câu hỏi nào; kết quả không rỗng không đổi.
- **Kiểm chứng**: test tool 7 trường hợp đúng; hỏi lại câu #20 qua API 3 lần → cả 3 gọi thẳng `file` và nêu đúng
  03-14, 03-15. Lưu ý: nhánh gợi ý khi rỗng mới được test ở tầng tool, chưa thấy agent đi qua nhánh đó (vì mô tả mới đã
  đủ để chọn đúng ngay lần đầu).
- **Chưa sửa**: câu #21 (bộ phân loại ý định luôn trả NO cho câu hỏi theo khoảng ngày) — đã chẩn đoán, chờ quyết định.
- **File**: `tools/definitions.py`, `tools/handlers.py`.

## 2026-10-05 — Ghi nhận: Bonferroni phụ thuộc số ngày được hỏi (cần nghiên cứu thêm)

- Cùng một ngày sát ngưỡng có thể bị flag khi hỏi 1 ngày nhưng không khi hỏi cả tháng (ví dụ số trong
  `COMPUTATIONAL_APPROACHES.md`, rủi ro #6). Chưa có thực nghiệm, chưa chọn hướng xử lý.
- Eval anomaly: mỗi lần chạy lưu ra file riêng `anomaly_eval_results_<ngày_giờ>.json`, không ghi đè kết quả cũ
  (`anomaly_eval_results.json` — bản 20 câu, Modified Z-score — được giữ nguyên).

## 2026-10-05 — Bộ eval anomaly: 20 → 24 câu, bỏ gợi ý, sửa nhãn

- **Bỏ gợi ý lộ đáp án**: #6 ("may work shifts"), #7 ("works rotating shifts"), #18 ("broke pattern") viết lại tự nhiên.
- **Sửa nhãn phương pháp**: các câu volume (#9, 10, 11, 13, 20) `modified_zscore` → `poisson_tail`.
- **Thêm 4 câu volume theo khoảng ngày** (#21 một ngày, #22 một tuần, #23 ngày thường khi spike nằm ngoài khoảng, #24 email
  một ngày) — đúng lỗi baseline vừa sửa; trước bản sửa #21/#22 sẽ trả lời "ổn định" sai.
- **Chưa thêm** câu time theo khoảng ngày (nhánh time còn lỗ hổng cùng loại, chưa quyết định sửa).
- **Kết quả**: Track A 24/24. Track B (qua LLM) chưa chạy lại trên bộ mới.
- **File**: `eval/anomaly_eval.py` (gitignored), `docs/architecture.html`.

## 2026-10-05 — Volume: baseline = toàn bộ lịch sử, chỉ chấm ngày trong khoảng hỏi

- **Vấn đề**: hỏi "ngày 23/03" hoặc "tuần 23–29/03" → baseline chỉ có 1 ngày/1 điểm mỗi thứ → spike 40 file bị coi
  là bình thường (trả lời "ổn định" sai).
- **Sửa**: `detect_anomalies` (volume) lấy baseline từ toàn bộ lịch sử user, truyền `score_days` cho
  `analyze_daily_volume_pattern` để chỉ chấm/báo các ngày trong khoảng hỏi. Không thêm tham số tự chọn (không dùng "N tuần").
- **Kết quả**: BQW0318 hỏi 1 ngày / 1 tuần đều bắt đúng 23/03 (p=2e-28); ngày thường 10/03 không flag; các user benign không đổi.
- **Rủi ro đã ghi** (đổi thói quen, ngày 0 sự kiện không đếm, lịch sử ngắn, Bonferroni phụ thuộc số ngày, nhánh time chưa
  sửa...) ở mục 2b của `COMPUTATIONAL_APPROACHES.md` để đưa vào Limitations của paper.
- **File**: `tools/handlers.py`, `tools/pattern_detection.py`, `docs/COMPUTATIONAL_APPROACHES.md`.

## 2026-10-04 — Volume: Modified Z-score → Poisson upper-tail + Bonferroni

- **Vấn đề (thấy trên WSG0738)**: user rất đều (1 logon/ngày, MeanAD=0.10) → "2–3 logon/ngày" cho M = 7.7–15.4 ≥ 3.5
  → báo nhầm. Modified Z-score không hợp dữ liệu *đếm* khi baseline nhỏ. Ngưỡng đếm cố định (5/10/20) bị loại vì cảm tính.
- **Sửa**: chỉ nhánh volume. λ = median theo thứ (min 1) → `p = P(X ≥ count | Poisson(λ))`, flag khi `p < 0.001/N_ngày`
  (Bonferroni). Time/DBSCAN/Isolation Forest giữ nguyên. Chuỗi "How it was computed" của volume viết lại (Step 1–6).
- **Floor λ ≥ 1** để weekday chưa từng có hoạt động không bị coi là "rate = 0" (nếu không mọi count ≥ 1 đều bị flag).
- **Kết quả**: WSG0738 / LXR0605 / ZQF0417 / HVB0146 không flag; BQW0318 (40 vs 3.5, p=2e-28), DMV0184, JHT0729 flag đúng;
  test tổng hợp 4 spike cùng tuần cũng bắt đủ (spike 62 vs λ=33 chỉ vừa đủ, p=4e-6 < 3.6e-5). Eval Track A: 20/20.
- **Nguồn**: Turcotte et al. (điểm = xác suất đuôi trên Poisson), Dunn 1961 (Bonferroni) — PDF `paper/23,24_*`.
  Sapegin et al. MSPN 2015 (`paper/26_*`) chỉ là cùng họ Poisson cho số lần logon, ta KHÔNG triển khai theo paper này.
  Floor λ và α=0.001 là lựa chọn thiết kế, không lấy từ paper.
- **Ghi chú tham số**: cách diễn giải chọn α = 0.001 (ngân sách báo nhầm ~1 user/1000) nằm ở mục 2b của
  `COMPUTATIONAL_APPROACHES.md`; chưa có phân tích độ nhạy (để sau).
- **File**: `tools/pattern_detection.py`, `docs/COMPUTATIONAL_APPROACHES.md`, `docs/architecture.html`.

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
