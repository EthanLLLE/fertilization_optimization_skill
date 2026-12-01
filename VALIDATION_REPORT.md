# v2 外部規則與原始－對偶驗證交付（2026-11-20）

## 結果

- 修改前基準：70 passed。
- 新增 v2 初始失敗測試：8 failed、2 passed，記錄 audit/v2_before.txt。
- 擴充邊界測試重現分地常數、只有全期規則、忽略未知修正欄位問題：3 failed、27 passed，audit/v2_extended_before.txt。
- 核准失敗分層回報及未知規則欄位：2 failed、22 passed，audit/v2_boundary_before.txt。
- 錯誤目標函數注入：1 failed，audit/v2_model_before.txt；已增加標準 LP 與養分模型的獨立比對。
- 最終實際執行 `.venv/bin/python -m pytest -q`：**105 passed，1 warning**，audit/v2_after.txt。
- skill-creator quick_validate：Skill is valid!
- 實際 CLI 執行 examples/skill_v2_alternatives.json 成功；輸入輸出範例保存 examples/。
- 警告來自環境 anyio pytest plugin 使用將在 pytest 10 移除的 CallSpec2 別名，非測試失敗。

## 變更與獨立預期答案

新增 scripts/skill_v2.py：外部核准與適用條件選規則、三養分分期／全期模型、信用扣抵、原指定及允許替代產品求解、三層回報及條件式發布。
新增 scripts/continuous_lp.py：連續 LP、兩階段最小限制偏差診斷。
擴充 scripts/primal_dual_validator.py：通用有號 G/h、非負變數 LP 憑證，獨立驗證 gap、互補鬆弛、目標與殘差。
既有 calculator CLI 新增版本分流；optimization_model 舊路徑亦強制加入既有 primal-dual 驗證，仍僅供稽核。舊貪婪計算不冒稱全域最適。

| 測試輸入（全為合成數學資料） | 獨立預期與實際 |
|---|---|
| N=10、P₂O₅=2、K₂O=5；單質成分 0.5、0.2、0.5 | 產品重量 20+10+10=40 kg/ha；2 ha=80 kg；通過 |
| 只有 0.1/0.1/0.1 複合肥，上述三養分精確目標 | 原問題不可行；最小偏差中位數供應 5，偏差 5+3+0=8，產品 50 kg/ha；通過 |
| 原指定複合肥不可行，加入三種單質產品 | 替代候選集可行且對偶驗證通過；另列原指定最小違反診斷；通過 |
| N=10、P=2，單產品兩成分都為 1 | 最小偏差 8，第一階段 x∈[2,10]；第二階段最小重量 x=2；通過 |
| 兩期各需上述三養分，並要求全期 N=20 | 最小重量 80 kg/ha；分期及全期限制同時成立；通過 |
| N 已施12，但推薦上限10 | 剩餘上限 -2，未截零；不可行診斷最小超量2；通過 |
| 改寫實際 LP 的 c=0，仍取得自身正確對偶證書 | 模型比對 FAIL、禁止發布；通過 |

另含土壤方法／區間端點、一般規則獨立使用、外部核准缺漏、錯置作物／期作、規則衝突、成分／單位／面積錯誤、零推薦量、取整不可行、可行非最適、缺憑證、多重最適、通用無界案例、數值失敗不可觸發放寬、倍率不變性及舊介面迴歸。
Hypothesis 未安裝；使用明確倍率參數化測試驗證數學不變性，沒有宣稱執行隨機 property-based testing。

## 發布與限制

1. Evidence PASS 代表輸入具有外部核准紀錄且適用性檢查通過，不是重新查證手冊。沒有正式 SQL/RAG 回傳樣本、認證或平台環境，未進行正式服務串接與部署；MaiAgent 必須防止使用者自行偽造 approval。
2. 數學測試不是手冊 ground truth；本次依使用者調整不重建手冊資料庫，也不將未核對 OCR 作正式規則。
3. 土壤 pH/EC 及其他農藝風險不採用舊通用門檻。外部須將必要風險表達為適用條件或 pending_issues。沒有宣稱檢查所有農藝風險。
4. 最適性限當次產品候選集合。指定產品可行就不搜索替代產品。浮點 NUMERICALLY_VERIFIED 不是嚴格形式化證明；沒有獨立不可行性憑證，INFEASIBLE 是求解器判定。
5. 最小偏差按限制列等權計算；全期及分期重疊可能重複計入，不能解讀為實體養分損失或農藝風險。放寬方案永不授權為合格處方。
6. 已施肥輸入須由外部依核准 credit 規則正規化為有效 kg/ha；不自行推測礦化率或把 ppm 扣抵。無原始重量／有效量換算依據時不能自動處理。
7. 庫存、整數包裝、固定成本、單次施用限制不支援。發布旗標針對未取整連續解；三位小數可能不再可行，必須檢查 rounded_display_feasible。
8. 此資料夾不是 Git 儲存庫；未做 commit。修改前檔案備份在 audit/before_v2/。既有 audit/ 與 PDF OCR 中間資料未改作正式運作來源。

整合契約見 MAIAGENT_INTEGRATION.md。

---

# 歷史驗證紀錄（下列舊版全數禁止發布描述已由上述 v2 契約取代）

# 施肥計算審查與驗證報告

日期：2026-11-19。此報告驗證程式行為，不證明田間農藝效果。

## 基線與證據

開始時 `git status --short` 回報不是 Git 儲存庫；未初始化、提交或覆寫歷史。
原始五個模組保存於 `audit/original_scripts/`。不存在 validate_fertilizer.py 或 test_validator.py，均為本次新增。
原有測試：16 通過、1 失敗（Markdown 未包含 NEED_MORE_DATA 狀態字串）。
先新增重現測試並執行：11 失敗、3 通過；修正後 14 通過。
完整紀錄：`audit/baseline.txt`、`audit/regressions_before.txt`、`audit/regressions_after.txt`、`audit/full_tests.txt`。
執行環境 Python 3.11.4、SciPy 1.11.2、pytest 9.2.0；完整測試 49 通過，1 個外部 anyio pytest plugin 棄用警告。
Hypothesis 未安裝，使用固定種子 20261119 的 100 組生成案例驗證面積逆轉換與單肥最適值不變性，非 Hypothesis shrinking。

## 五模組資料流

unit_converter 將面積轉為 ha；soil_matrix 由土壤檢測產生分級與係數；fertilizer_calculator 讀取推薦量及來源；fertilizer_db 先做 base × area × factor，再扣一次 Credit，按分期比例分配，再以 P→N→K 貪婪法配肥。此路徑沒有 LP 最適性、總養分上界或包裝整數保證。
optimization 是獨立路徑：成分使用 0–1 質量比例，資料庫路徑使用 0–100 百分比，P、K 分別表示 P2O5、K2O；不得將元素 P/K 直接混入。LP 確實是 min Σx、Ax≤U、−Ax≤−L、x≥0。

## 七個疑點的輸入、結果與修正

| 疑點／測試 | 輸入與預期 | 修正前實際／根因 | 修正後 |
|---|---|---|---|
| 補鉀引用 | 尿素與氯化鉀，需求 [46,0,60]；供應應 [46,0,60] | 回報 N=92；K 分支引用 best_n_fert | 使用 best_k_fert，測試通過 |
| 不完整方案 | 只有尿素，需求 [46,10,60]；應失敗 | 無狀態且輸出部分方案 | stage 狀態 INFEASIBLE；獨立平衡 FAIL；正式處方阻擋 |
| 不合法成分 | −0.1、1.1、NaN、Infinity | 接受不合法值或拋出求解器例外 | INVALID_INPUT；通過 |
| 未確認預設 | 只有 rule_id、無 base_npk_ha | 使用 [150,60,100] | NEED_MORE_DATA；不產生方案 |
| 方法不相容 | Olsen P=1 | 雖有警告仍乘 1.3 | 不分級、不補正，方法未通過，正式處方阻擋 |
| 求解狀態 | 注入 status 1/2/3/4 | 全部 INFEASIBLE | LIMIT_REACHED/INFEASIBLE/UNBOUNDED/NUMERICAL_FAILURE |
| 高風險 | pH=4.5 或 EC=3 dS/m | 原本即 AMENDMENT_FIRST | 保留原門檻及阻擋，兩例皆通過 |

狀態 3 是 mock 路由測試，不是真實無界例：本模型 x≥0 且目標 Σx≥0，非空可行集合不可能向負無限無界。HiGHS status 4 也可能是其他求解器問題，保留原始 message/status 供判讀。

## 驗證範圍與安全契約

新增驗證器不呼叫求解器。依成分資料獨立重算供應，檢查負值、有限數、上下界、回報 objective、回報 supply、重複或未知產品。LP 使用 1e-7 絕對容許差；輸出產品重量不再先四捨五入。舊介面的兩位小數欄位使用 0.005 kg 顯示誤差界，分期加總累計該誤差。

LP 取得 inequality marginals，以 Bx≤b、y≤0、Bᵀy≤1、primal objective≈bᵀy 獨立核對對偶下界及 gap。僅可行而無憑證為 INCONCLUSIVE。這是浮點數數值檢查，不是精確實數形式化證明；大尺度病態模型可能保守拒絕。多重最適解測試以兩種同成分肥料驗證相同目標，不要求唯一配方。

有定義的 stock_kg_per_ha、package_kg_per_ha 可在獨立驗證器檢查，但目前 LP 不建模，求解端拒絕 UNSUPPORTED_MODEL。包裝單位刻意指定每公頃；實際包裝 kg/全田須另做面積模型。stages、single_application_limits、area 的 LP 擴充契約尚未實作，回報 INCONCLUSIVE；不得當作已驗證。舊路徑分期守恆、各期供應、面積縮放、Credit 扣減均檢查；原單次 40/50 kg/ha 僅為待審查警告，不是硬限制。

所有 run_calculator/CLI 結果強制帶 validation、prescription_authorized；目前後者固定 false，因本專案尚無可信規則核准儲存庫。JSON 原有候選欄位保留供稽核，Markdown 不發布用量表或土壤改良用量。驗證總狀態優先序 FAIL > INCONCLUSIVE > REQUIRES_EXPERT_REVIEW > PASS，逐項 checks 保留三類結果，不能只看總狀態。

## 農藝規則盤點及剩餘風險

以下均 REQUIRES_EXPERT_REVIEW，未改動門檻來使測試通過：

- soil_matrix：pH 5/5.6/6.8/7.5、EC 0.8/1.5/2.5、OM/P/K 分級及 NPK 調整倍率，未具逐條 rule_id、來源定位、版本、作物適用性。EC 萃取方法、pH 方法及 OM 方法未建模；單位相同不代表方法相容。
- 土壤改良 1200/2000 kg/ha、分地四捨五入量及等待週數未驗證；原始診斷值只作稽核，不作正式建議。
- 資料庫肥料標示沒有可信批次檢驗或登記來源；成分計算驗證以輸入成分為條件，非成分真實性證明。
- Credit 的堆肥預設 2-2-2、20–40% 可利用率、殘體 0.7/0.8、區間平均採計均欠核准依據。鉀採 r_max 的註解「全可利用」與實作不一致，未自行更改農藝假設。四來源合成測試可確認算術 [18.5,25.5,33]，不能確認其可利用率真實性。資料沒有來源事件 ID，無法識別使用者重複列入同一施肥事件。
- 作物需求、分期預設 40/30/30 等、單次限量、密度預設 400 株/ha 均需核准；缺少推薦量已禁止預設，其他預設僅留研究候選。
- CAUTION 原文字聲稱已減量但沒有強制減量邏輯；新版對外 Markdown 不再作此聲明。
- P/K 不相容方法不套係數，但 SoilTestReport 舊建構函式仍有預設方法；正式處方一律阻擋，未把預設視為來源證據。
- 數學檢查不是完整來源認證。下一階段需受控且不可由呼叫者任意聲稱核准的規則 registry，逐條保存 source/location/version/crop/system/method/unit/period/reviewer/approval，再開放處方發布。

## 相容性

原 CLI、函式名與主要 JSON 欄位保留；必要行為改變為拒絕缺少推薦量／不合法比例，並不發布未核准 Markdown 處方。兩個舊測試已改為安全契約：不要求未核准 Markdown 列出產品、拒絕不守恆分期；另直接測單次警告。內部函式仍是研究用 API，不是正式建議發布入口。

MaiAgent 實際 sandbox、Python/SciPy 版本及依賴安裝能力未連線確認；只完成本地執行整合，不宣稱已部署平台。
