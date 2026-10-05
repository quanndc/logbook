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
- **Vai trò**: bắt điểm lệch xa baseline khi dữ liệu là 1 cụm — **chỉ cho time-of-day** (dữ liệu liên tục).
  Volume (dữ liệu đếm) đã chuyển sang Poisson, xem mục 2b.
- **Vì sao chọn**: dùng **median/MAD** nên **không bị kéo lệch bởi chính outlier** cần tìm
  (breakdown point 50%) — mạnh hơn z-score dùng mean/stddev.
- **Code**: `_modified_zscore()`, `MODIFIED_ZSCORE_THRESHOLD = 3.5`.
- **Nguồn**: Iglewicz & Hoaglin (1993), *How to Detect and Handle Outliers*, ASQC Quality Press,
  ISBN 978-0873892476.

## 2b. Poisson upper-tail + Bonferroni — volume (số lần/ngày)

- **Công thức**: với mỗi ngày, `λ = median` số đếm của **cùng thứ trong tuần** (tối thiểu `LAMBDA_FLOOR = 1`),
  điểm bất thường là xác suất đuôi trên:
  ```
  p = P(X ≥ count | X ~ Poisson(λ))        flag nếu  p < α = 0.001 / N_ngày   (và count > λ)
  ```
- **Vai trò**: mọi câu hỏi về **số lượng/ngày** (file, email, USB, http, logon) đều đi qua đây.
- **Vì sao đổi từ Modified Z-score**: số đếm là dữ liệu *count*, không phải liên tục. Với user cực đều
  (1 logon/ngày → MeanAD = 0.10), lệch +1 cũng cho M = 7.7 ≥ 3.5 → báo nhầm "2 logon vs 1" là bất thường
  (lỗi thật thấy ở WSG0738). Poisson tự biết 1→3 là thường (p ≈ 8%) còn 3→40 là bất khả thi (p ≈ 10⁻²⁸),
  **không cần ngưỡng đếm tự chế** (5/10/20).
- **Floor λ**: weekday chưa từng có hoạt động (median 0) không có nghĩa tỉ lệ thật bằng 0; nếu để λ = 0 thì
  mọi count ≥ 1 đều "bất khả thi". Floor λ ≥ 1 chặn điều này (lựa chọn thiết kế, không lấy từ paper).
- **Bonferroni**: kiểm tra N ngày cùng lúc → chia α cho N để giữ xác suất báo nhầm tổng thể.
- **Vì sao chọn α = 0.001 (để ghi vào paper)** — KHÔNG có nghiên cứu nào chứng minh 0.001 là con số đúng cho bài
  toán này; đây là tham số do ta chọn, có cách diễn giải như sau:
  - Bonferroni: nếu mỗi ngày dùng mức `α/N` thì xác suất user **không có gì bất thường** mà vẫn bị báo ít nhất
    1 ngày trong cả khoảng thời gian ≤ α (family-wise error rate).
  - Với α = 0.001: ≤ 0.1% user bình thường bị báo nhầm → trung bình khoảng **1 user / 1000 user** (CERT r4.2 có
    ~1000 user ⇒ kỳ vọng ~1 báo nhầm cho cả tổ chức mỗi lần quét).
  - Nên α được chọn theo **ngân sách báo động nhầm** mà nhà điều tra chấp nhận được; 0.001 là mức nghiêm, hợp với
    việc điều tra cần ít báo động nhầm. Mức 0.05 phổ biến trong thống kê cổ điển (Fisher) nhưng sẽ cho ~50 user
    báo nhầm / 1000 user — quá nhiều cho anomaly detection.
  - **Việc còn lại**: phân tích độ nhạy (α = 0.01 / 0.001 / 0.0001) trên dữ liệu có nhãn (CERT insider labels).
- **Baseline = TOÀN BỘ lịch sử của user, chỉ chấm điểm các ngày trong khoảng được hỏi** (đã làm). Trước đó baseline
  chỉ lấy từ khoảng được hỏi → hỏi 1 ngày/1 tuần thì mỗi thứ chỉ có 1 điểm, spike 40 file bị coi là "bình thường"
  (báo an toàn khi không an toàn). Chọn "toàn bộ" thay vì "N tuần liền trước" để **không thêm con số tự chọn**; chi
  phí tính toán không đáng kể (ES trả 1 số/ngày, ~500 dòng cho 17 tháng).
- **TODO (để sau)**: (a) độ nhạy α và floor λ (0.5 / 1 / 2) trên CERT có nhãn — không thể suy ra bằng lý thuyết;
  (b) nghiên cứu cách xử lý Bonferroni phụ thuộc số ngày được hỏi (xem rủi ro #6).

**Rủi ro / hạn chế của nhánh volume (ghi vào Limitations của paper)**
1. **Đổi thói quen / đổi vai trò (concept drift)**: baseline từ toàn bộ lịch sử bị lịch sử cũ kéo lệch → có thể
   bỏ sót hoặc báo nhầm sau khi user đổi công việc. Median chống chịu một phần. Hướng sau: cửa sổ trượt hoặc phát
   hiện điểm đổi (change-point) — cần thêm tham số, chưa làm.
2. **Ngày không có sự kiện nào KHÔNG được đếm** (ES `min_doc_count=1`) → λ là "mức của ngày CÓ hoạt động", không
   phải mức trung bình mọi ngày; với user hoạt động thưa, một ngày hoạt động bình thường có thể bị coi là bình thường
   dù hiếm khi xảy ra.
3. **Lịch sử ngắn** → mỗi thứ ít điểm, median dao động; chưa có ngưỡng "tối thiểu bao nhiêu ngày" (sẽ là 1 con số
   tự chọn nữa).
4. **Baseline bị nhiễm** nếu ≥ 50% số ngày của một thứ là spike (breakdown point 50% của median).
5. **Poisson giả định phương sai = trung bình**; dữ liệu thật thường tản hơn → có thể nhạy hơn thực tế.
6. **Bonferroni phụ thuộc số ngày được chấm — CẦN NGHIÊN CỨU THÊM**: ngưỡng mỗi ngày là α/N với N = số ngày được
   hỏi, nên cùng một bằng chứng cho kết quả khác nhau tùy câu hỏi rộng hay hẹp. Ví dụ λ = 3.5, một ngày có 12 sự
   kiện (p = 2.9e-4): hỏi riêng ngày đó (N=1, ngưỡng 1.0e-3) → flag; hỏi cả tháng (N=28, ngưỡng 3.6e-5) → không flag.
   Chỉ ảnh hưởng ngày sát ngưỡng (với λ=3.5: khoảng 11–14 sự kiện); spike lớn (vd 40, p=2e-28) và ngày bình thường
   không bị ảnh hưởng. Về mặt thống kê là nhất quán (tỉ lệ báo nhầm của cả cuộc điều tra ≤ α) nhưng gây kết quả
   không ổn định giữa các câu hỏi. Chưa kiểm tra bằng thực nghiệm. Hướng cần nghiên cứu: (a) giữ Bonferroni và nêu
   rõ trong Limitations; (b) dùng ngưỡng cố định theo số ngày của baseline (ổn định hơn, nhưng lỏng hơn khi hỏi ít
   ngày); (c) kiểm soát FDR thay vì FWER. Chưa chọn.
7. **Tham số chọn tay**: α = 0.001, floor λ = 1, nhóm theo thứ-trong-tuần (chưa so với tháng/cửa sổ trượt); chưa có
   phân tích độ nhạy trên dữ liệu có nhãn.
8. **Nhánh time (giờ đăng nhập) vẫn dựng baseline chỉ từ khoảng được hỏi** và bị giới hạn 300 sự kiện → hỏi 1
   ngày thì không có giờ "thường lệ" để so. Chưa sửa.
9. **Chỉ 1 chiều (số đếm/ngày)**; không bắt tổ hợp nhiều tín hiệu hay chuỗi hành vi.
- **Giới hạn đã biết**: nếu ≥ 50% số ngày của một thứ là spike thì median (λ) bị kéo lên, p của các spike
  yếu hơn nhích lại gần ngưỡng (test: spike 62 vs λ=33 → p = 4e-6, vẫn qua α = 3.6e-5 nhưng sát). Poisson
  giả định phương sai = trung bình; dữ liệu tản hơn (overdispersed) thì có thể nhạy hơn thực tế.
- **Code**: `analyze_daily_volume_pattern()`, `VOLUME_ALPHA`, `LAMBDA_FLOOR`.
- **Nguồn**:
  - Turcotte, Moore, Heard & McPhall, *Poisson Factorization for Peer-Based Anomaly Detection* (preprint,
    Los Alamos / Imperial; anomaly score = upper-tail probability `Pr(Y ≥ y)` dưới mô hình Poisson).
    File: `paper/23_PoissonFactorization_PeerAnomaly_Spiral.pdf`. *Paper ước lượng λ bằng factorization theo
    nhóm đồng nghiệp; ta dùng median theo thứ — phiên bản rút gọn, không phải bản sao.*
  - Sapegin et al., *Poisson-Based Anomaly Detection for Identifying Malicious User Behaviour*, MSPN 2015,
    LNCS 9395, pp. 134–150. File: `paper/26_PoissonBased_Sapegin_MSPN2015.pdf`. **Chỉ là cơ sở "Poisson mô hình
    hóa số lần logon" (cùng họ), KHÔNG phải bản triển khai của paper này.** Paper dùng: đếm theo khoảng 15 phút
    trên mỗi {nhóm user, máy}, λ = trung bình, so **xác suất điểm** `P(x)=e^-λ·λ^x/x!` với ngưỡng, kiểm tra nhóm
    trước rồi mới tới từng user, ngưỡng tự chọn bằng elbow method. Ta khác ở cả 5 điểm: đếm theo ngày, theo từng
    user, λ = median theo thứ, xác suất **đuôi trên** (theo Turcotte), ngưỡng Bonferroni (theo Dunn).
  - Dunn (1961), *Multiple Comparisons Among Means*, JASA 56(293):52–64 (nguồn hiệu chỉnh Bonferroni).
    File: `paper/24_Dunn_MultipleComparisons_JASA1961.pdf`.

---

## 3. DBSCAN — khi dữ liệu đa cụm (ca xoay)

- **Cách hoạt động**: phân cụm theo mật độ; điểm không thuộc cụm dày nào bị gán nhãn −1 (noise) =
  outlier. `eps` lấy theo std của dữ liệu, `min_samples` theo kích thước mẫu.
- **Vai trò**: thay Modified Z-score ở nhánh **multimodal** của phân tích thời gian — giữ lại các cụm
  hợp lệ (vd 2 ca làm việc), chỉ flag điểm nằm ngoài mọi cụm.
- **Vì sao chọn**: không giả định 1 baseline duy nhất, nên không flag nhầm người ca xoay; vẫn bắt được
  lần đăng nhập "lạc" không thuộc ca nào.
- **Lưu ý thiết kế**: **volume (đếm theo ngày) KHÔNG dùng DBSCAN** — một ngày spike là outlier cao,
  không phải "cụm thứ hai". Volume dùng Poisson (mục 2b) (2 spike giống nhau nếu để DBSCAN với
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
- **Baseline theo từng thứ-trong-tuần cho volume**: mỗi ngày so số lượng với **median (λ) của đúng thứ đó**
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
                 ├─ VOLUME: λ = median theo thứ-trong-tuần → Poisson upper-tail P(X≥count) + Bonferroni (chỉ lệch lên)
                 └─ POPULATION: Isolation Forest trên 4 tín hiệu × toàn bộ user → percentile
```
