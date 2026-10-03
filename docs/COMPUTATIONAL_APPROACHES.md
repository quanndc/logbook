# LogBook — Các approach tính toán & intent-classifier

Tài liệu này chỉ mô tả **các phương pháp tính toán** dùng trong lớp phát hiện anomaly
(`tools/pattern_detection.py`) và **intent-classifier** định tuyến câu hỏi (`agent/agent.py`).
Mỗi mục: *công thức/cách hoạt động · vai trò trong hệ thống · vì sao chọn · nguồn tham khảo*.

---

## 0. Bài toán & nguyên tắc chung

- **Bài toán**: trả lời "hành vi của user này có bất thường không?" — không thể dùng ngưỡng cứng
  (ví dụ off-hours = trước 7h/sau 19h), vì cái bình thường của người ca đêm lại là bất thường của
  người ca ngày. Phải so với **baseline riêng của chính user** (hoặc so với cả population).
- **Nguyên tắc**: toàn bộ tính toán là **Python thuần, deterministic, reproducible**. Mọi điểm rẽ nhánh
  do **kiểm định thống kê khách quan** quyết định, **không để LLM đoán**. LLM chỉ dùng để diễn giải kết
  quả thành câu trả lời.

---

## 1. Hartigan's Dip Test — quyết định 1 cụm hay nhiều cụm

- **Cách hoạt động**: kiểm định phi tham số đo độ "lệch khỏi phân phối đơn đỉnh (unimodal)". Trả về
  p-value cho giả thuyết H0 = "dữ liệu unimodal". Dùng ngưỡng `p > 0.05` ⇒ coi là **unimodal**
  (1 cụm); ngược lại **multimodal** (nhiều cụm).
- **Vai trò**: là "công tắc" chọn thuật toán phát hiện outlier cho dữ liệu **thời gian**:
  - unimodal → dùng **Modified Z-score** (mục 2).
  - multimodal → dùng **DBSCAN** (mục 3).
- **Vì sao cần**: người làm **ca xoay** (tuần sáng / tuần đêm) có 2 cụm giờ hợp lệ. Nếu áp
  Modified Z-score (giả định 1 baseline) lên họ sẽ flag nhầm cả một cụm. Dip test phát hiện "đây là
  2 cụm hợp lệ" một cách khách quan, không phải do mình đoán.
- **Code**: `_is_unimodal()` trong `tools/pattern_detection.py` (thư viện `diptest`).
- **Nguồn**: Hartigan & Hartigan (1985), *The Dip Test of Unimodality*, Annals of Statistics
  13(1):70-84, DOI 10.1214/aos/1176346577.

## 2. Modified Z-score (median/MAD) — bắt outlier khi 1 cụm

- **Công thức**:
  ```
  M_i = 0.6745 · (x_i − median) / MAD           (MAD = median|x_i − median|)
  ```
  Gắn cờ outlier khi `|M_i| ≥ 3.5` (ngưỡng do Iglewicz-Hoaglin đề xuất qua mô phỏng, tương đương
  false-positive rate của quy tắc z-score cổ điển |z|>3).
- **Fallback MeanAD khi MAD = 0** (khi >50% điểm trùng median, hay gặp với count số nguyên nhỏ):
  ```
  M_i = (x_i − median) / (1.253314 · MeanAD)     (MeanAD = mean|x_i − median|)
  ```
  Nếu dùng MAD≈0 cố định thì một lệch ±1 tầm thường cũng thành "vô cùng bất thường" → false positive.
  Đây chính là fallback Iglewicz-Hoaglin khuyến nghị cho đúng tình huống này.
- **Vai trò**: bắt điểm lệch xa baseline khi dữ liệu là 1 cụm (cả time-of-day lẫn volume).
- **Vì sao chọn**: dùng **median/MAD** nên **không bị kéo lệch bởi chính outlier** cần tìm
  (breakdown point 50%) — mạnh hơn z-score dùng mean/stddev.
- **Code**: `_modified_zscore()`, `MODIFIED_ZSCORE_THRESHOLD = 3.5`.
- **Nguồn**: Iglewicz & Hoaglin (1993), *How to Detect and Handle Outliers*, ASQC Quality Press,
  ISBN 978-0873892476.

## 3. DBSCAN — khi dữ liệu đa cụm (ca xoay)

- **Cách hoạt động**: phân cụm theo mật độ; điểm không thuộc cụm dày nào bị gán nhãn −1 (noise) =
  outlier. `eps` lấy theo std của dữ liệu, `min_samples` theo kích thước mẫu.
- **Vai trò**: thay Modified Z-score ở nhánh **multimodal** của phân tích thời gian — giữ lại các cụm
  hợp lệ (vd 2 ca làm việc), chỉ flag điểm nằm ngoài mọi cụm.
- **Vì sao chọn**: không giả định 1 baseline duy nhất, nên không flag nhầm người ca xoay; vẫn bắt được
  lần đăng nhập "lạc" không thuộc ca nào.
- **Lưu ý thiết kế**: **volume (đếm theo ngày) KHÔNG dùng DBSCAN** — một ngày spike là outlier cao,
  không phải "cụm thứ hai". Volume dùng thẳng Modified Z-score (2 spike giống nhau nếu để DBSCAN với
  min_samples nhỏ sẽ tự thành 1 cụm và thoát phát hiện).
- **Code**: `_density_outliers()`.
- **Nguồn**: Ester, Kriegel, Sander & Xu (1996), *A Density-Based Algorithm for Discovering Clusters...*,
  KDD-96 (PDF mở: `paper/21_DBSCAN_Ester_KDD1996.pdf`).

## 4. Isolation Forest — xếp hạng anomaly so với cả population

- **Cách hoạt động**: dựng rừng cây ngẫu nhiên cô lập từng điểm; điểm dễ bị cô lập (đường đi ngắn) =
  anomaly. Chấm trên ma trận **toàn bộ user × 4 tín hiệu rủi ro** (off-hours logon, device connect,
  removable-media file, external email) → trả về **percentile/hạng** của 1 user trong population.
- **Vai trò**: trả lời "user này bất thường tới đâu **so với mọi người khác**" (đa biến, cùng lúc 4 tín
  hiệu) — bổ sung cho `compute_risk_score` (chỉ cho điểm tuyệt đối theo trọng số tay).
- **Vì sao chọn**: xử lý tốt đa chiều, tuyến tính theo dữ liệu, không cần nhãn train; nhìn
  **tương đối theo population** thay vì ngưỡng tuyệt đối.
- **Code**: `analyze_population_outlier()` + `handlers.rank_user_anomaly()` (4 aggregation ES để dựng
  ma trận population).
- **Nguồn**: Liu, Ting & Zhou (2008), *Isolation Forest*, ICDM 2008, DOI 10.1109/ICDM.2008.17
  (PDF mở: `paper/22_IsolationForest_Liu_ICDM2008.pdf`).

## 5. Hai kỹ thuật tiền xử lý quan trọng

- **Thống kê vòng tròn cho giờ trong ngày (circular statistics)**: giờ là dữ liệu vòng tròn — 23h và
  1h thực ra **gần nhau**, không cách nhau 22 đơn vị. Chuyển giờ thành góc `θ = giờ/24·2π`, tính
  circular mean qua `atan2(mean sin, mean cos)`, rồi lấy khoảng cách góc (wrap đúng vòng) trước khi áp
  dip test / Modified Z-score. Nếu dùng hiệu số tuyến tính thô sẽ sai hoàn toàn quanh mốc nửa đêm.
  Code: `_circular_hour_deviation()`.
- **Baseline theo từng thứ-trong-tuần cho volume**: mỗi ngày so số lượng với **median của đúng thứ đó**
  (thứ Hai so với các thứ Hai khác) — tương đương nhẹ của phần "seasonal" trong Seasonal-Hybrid ESD,
  tránh báo nhầm khi khối lượng vốn dao động theo ngày trong tuần. Code: `analyze_daily_volume_pattern()`.
- **Tách theo activity type**: logon (22h) và logoff (6h) tự nhiên ở 2 cụm giờ khác nhau → phân tích
  RIÊNG từng loại, nếu trộn chung thì ngay cả lịch đều đặn cũng bị coi là multimodal.

---

## 6. Intent-classifier — định tuyến câu hỏi tới lớp anomaly

- **Vấn đề**: agent 9B **hiểu** câu hỏi tốt (kể cả sai chính tả) nhưng **chọn tool không ổn định**
  (non-deterministic, ~80%): cùng câu hỏi lúc gọi `detect_anomalies` (đúng), lúc gọi
  `search_* + off_hours` (trông hợp lý nhưng bỏ sót anomaly so với baseline).
- **Giải pháp ban đầu (keyword router) — đã bỏ**: khớp chuỗi cứng ("abnormal", "bất thường"...). Giòn:
  typo "abnomally" (thiếu chữ r) là lọt → không fire → agent quay về chọn tool chập chờn.
- **Giải pháp hiện tại (intent-classifier)**: trước khi agent chính chạy, gọi **LLM 1 câu YES/NO**:
  *"câu này có hỏi về hành vi bất thường của user so với baseline của chính họ không?"*
  - **YES** → bơm "routing directive" buộc agent dùng `detect_anomalies` / `rank_user_anomaly`.
  - **NO** → chạy bình thường (câu đếm/scoped/risk-score không bị route nhầm).
  - Có **fallback keyword** nếu lời gọi classifier lỗi (không bao giờ làm gãy query thật).
- **Vì sao hiệu quả**: tận dụng đúng điểm mạnh của model (**hiểu nghĩa** → chịu typo & mọi cách diễn
  đạt, mọi ngôn ngữ), và giao cho nó bài **phân loại YES/NO** vốn ổn định hơn nhiều so với việc tự do
  chọn trong 11 tool. Tách bạch "hiểu ý định" (model giỏi) khỏi "chọn hành động" (model yếu).
- **Code**: `_classify_anomaly_intent()`, `_INTENT_CLASSIFIER_PROMPT` trong `agent/agent.py`.
- **Kết quả test**: classifier 6/6 (đúng cả typo "abnomally"/"arnomally", tiếng Việt, và nói NO đúng
  cho câu đếm/scoped/risk-score). Câu từng fail giờ route đúng và tìm ra anomaly.
- **Đánh đổi**: +1 lời gọi LLM nhỏ mỗi câu (~1-3s) đổi lấy routing robust.

---

## Sơ đồ quyết định (tóm tắt)

```
Câu hỏi
  └─ intent-classifier (LLM yes/no): có phải hỏi "bất thường vs baseline"?
       ├─ NO  → agent chạy bình thường (search_* / compute_risk_score / ...)
       └─ YES → buộc dùng detect_anomalies / rank_user_anomaly
                 ├─ TIME-OF-DAY: circular hours → Dip Test
                 │      ├─ unimodal   → Modified Z-score (MeanAD fallback nếu MAD=0)
                 │      └─ multimodal → DBSCAN
                 ├─ VOLUME: baseline theo thứ-trong-tuần → Modified Z-score (chỉ lệch lên)
                 └─ POPULATION: Isolation Forest trên 4 tín hiệu × toàn bộ user → percentile
```
