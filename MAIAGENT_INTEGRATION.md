# MaiAgent 外部規則／Skill v2 整合

## 邊界與信任

MaiAgent 查詢現有 SQL／RAG；本 Skill 不連資料庫，不重建手冊庫。
`approval` 是受信任 MaiAgent 適配層傳入的外部核准紀錄，不是密碼簽章，也不是 Skill 已核對原 PDF 的證明。不能讓終端使用者自行填核准欄位繞過外部審查。正式平台查詢格式、認證及核准紀錄查驗尚未提供，因此尚未完成平台端整合。

規則範例及測試全部是 SYNTHETIC TEST ONLY，不是農藝 ground truth。部署時必須替換成外部維護者已核對的正式規則與產品標示。

```mermaid
flowchart TD
 U[使用者提出施肥需求] --> C{必要資料齊全且明確？}
 C -->|否| F[AI 主動追問缺項並等待回答]
 F --> C
 C -->|是| T{已確認是否有土壤報告及已施肥紀錄？}
 T -->|否| F
 T -->|是| M[MaiAgent 查詢 SQL／RAG]
 M -->|尚缺規則要求的條件或資料| F
 M --> E[核准規則與產品資料 JSON]
 E --> V[Skill：規則相容性與模型驗證]
 V -->|NEED_MORE_DATA| F
 V --> S[指定肥料 LP]
 S -->|可行| D[獨立原始－對偶驗證]
 S -->|求解器回報不可行| A[加入允許替代產品再求解]
 S -->|求解器回報不可行| R[原指定產品最小違反量兩階段診斷]
 A --> D
 R --> Q[兩階段各自對偶驗證，禁止當作合格處方]
 D --> O[三層驗證報告及未取整方案]
```

## 呼叫

### 對話層資料收集閘門

MaiAgent 必須執行 [SKILL.md 的 AI 主動追問規則](SKILL.md#ai-主動追問規則)。作物、面積與單位、期作／期間、計算期別及適用栽培條件缺漏或含糊時，先追問並等待回答，不能補預設值後直接呼叫工具。土壤報告與已施肥紀錄在 JSON 仍是選填，但對話中必須先確認有無；未回答不得視為沒有或零施肥。已施肥而資料不明須補資料或由上游審查，不得省略扣抵後發布處方。

這是 MaiAgent 對話層的責任，Python CLI 不會自行與使用者對話。候選規則查詢可用於釐清應問的條件；必要資料未齊不得進入配肥計算。工具回報 `NEED_MORE_DATA` 時，對話層須將缺項轉為具體追問，收到回答後再更新輸入。規則核准資料仍由受控上游提供。

保持 `scripts/fertilizer_calculator.py --input ... --format json|markdown|both` 及 Python `run_calculator(dict)`。
JSON 新增 `schema_version: "2.0"` 走新路徑；沒有此欄位仍走舊路徑。未知版本拒絕。

```sh
.venv/bin/python scripts/fertilizer_calculator.py --input examples/skill_v2_single.json --format json
.venv/bin/python scripts/fertilizer_calculator.py --input examples/skill_v2_alternatives.json --format json
.venv/bin/python -m pytest -q
```

部署 scripts 同層完整目錄及 requirements-validation.txt 所列依賴；先在實際 MaiAgent Python 環境跑測試與合成 smoke test。沒有確認平台可安裝 SciPy，缺少或無法執行求解器將阻擋發布，不能由 LLM 補算最適值。

## v2 輸入契約

完整可執行範例位於 examples/skill_v2_*.json。

- `crop_name`、`period`：必填非空識別字串；作物別名由外部解析為相同正式名稱。
- `area: {value, unit}`：正有限數。支援 ha、公頃、m2、平方公尺、分地。1 分地沿用專案 0.0969917 ha；株數、每株或其他單位請先有依據地正規化。
- `stages`：非空且不重複的期別 ID 陣列；`["total"]` 表示只算全期，不能與其他期混列。若該作物期間只有 total 規則，退回全期並警告，不編造分期。
- `conditions`：栽培條件 key/value；規則列出的每個條件都必須精確相符。缺少判斷條件回 NEED_MORE_DATA。
- `soil`（選填）：以指標 ID 為 key，每項 `{value, method, unit}`。外部應保存採樣資料於來源系統，輸入必須對應同一田區／期間。方法及單位精確比對，不轉換不同萃取法，也不以 ppm 扣抵 kg/ha。
- `rules`：候選規則陣列；每列一個養分、一期，欄位如下。未知規則計算欄位拒絕，避免忽略額外修正。
- `products`：指定產品非空陣列；`alternative_products`：允許新增產品陣列。兩清單 product_id 必須全域唯一。
- `applied`（選填）：已由上游依核准 credit 規則換算的有效養分紀錄，見下文。
- `pending_issues`（選填）：非空即 REQUIRES_EXPERT_REVIEW。例如未解決的土壤風險、堆肥前提、來源衝突，不能只放在自然語言備註而讓計算通過。

每筆規則：

| 欄位 | 契約 |
|---|---|
| rule_id / version | 非空來源識別與版本，不由 Skill 推測最新版 |
| crop_name / period | 與查詢相符 |
| stage | 指定期別或 total（全期聯合限制） |
| nutrient | n、p2o5、k2o；分別表示 N、P₂O₅、K₂O |
| lower / upper / unit | 有限數，0 ≤ lower ≤ upper，kg/ha；同列同一養分、同一期間 |
| conditions | 必填建議使用 {}；有條件時全部精確比對 |
| source | document、page、table 皆非空；PDF頁碼與印刷頁碼由外部標明 |
| approval | status=APPROVED、reviewer、record_id；由受控上游提供 |
| independent_of_soil | 有土壤報告但採用一般規則時必須明確 true |
| soil（選填） | indicator、method、unit、min、max；min/max 可 null 表示開放端點，min_inclusive/max_inclusive 預設 true |
| soil_adjusted（選填） | 來源已調整的追溯標記；Skill 絕不再套通用土壤係數 |

選擇：方法／數值符合的 soil 規則優先於一般規則。同一 stage/nutrient 最高優先層多列即 RULE_CONFLICT，不取平均、不自行挑版本。每個待求期別必須有完整三養分規則；全期聯合限制可額外提供部分或全部養分。不從全期限制推導缺少的分期上下限。

產品每列 `{product_id,name,n,p2o5,k2o,basis:"mass_fraction",source}`。三養分皆須明列有限 [0,1]，例如 46% 氮輸入 0.46。不得使用預設產品成分冒充已查證標示。指定清單求解成功後不再搜尋替代清單，所以最適性僅對當次使用的候選集合成立。

`applied` 每列包含 `credit_rule_id,source,date,period,stage,unit:"kg/ha",basis:"N-P2O5-K2O",nutrients:{n,p2o5,k2o},approval`。三數值非負，表示經核准規則得出的有效扣抵，非原始土壤濃度。上游負責產品重量／堆肥／殘效轉換並記錄來源；本版不接受只有原始肥料重量而缺少換算依據的 credit。每筆對其期別及 total 各計一次，形成 L-credit、U-credit；上限為負仍保留，供不可行及超量診斷。只有全期資料時，applied 須先正規化為 total。

庫存、整包、整數、固定啟用成本、單次施用限制尚未建模，出現對應欄位回 UNSUPPORTED_MODEL。v2 未定義的頂層計算欄位亦拒絕。本版不使用 soil_matrix 的通用 pH/EC 門檻；需要的作物風險必須由外部規則適用條件或 pending_issues 明確表達，不能宣稱已做所有土壤安全評估。

## 輸出與發布

- `validation.evidence`：外部核准紀錄、所選原始規則、方法／條件檢查及未使用土壤數值警告。
- `validation.model`：獨立重建係數、扣抵上下限與面積換算。
- `validation.solution`：原始可行性、對偶可行性、gap、互補鬆弛、殘差及容許誤差。
- `model`：養分矩陣 B、剩餘 L/U、變數順序、產品、規則、credit；`solution.model` 是實際標準型 c/G/h。
- `solution.products`：未取整 kg/ha、全田 kg、三位小數展示值。`rounded_display_feasible=false` 時不得用展示值施作；未取整解仍是數學憑證的對象。實際秤量／包裝需另外建模。
- `specified_attempt`：原指定清單的求解結果；`used_alternatives` 表示曾擴充候選集，不保證每個替代產品都被選中。
- `diagnostic`：原指定清單不可行時，min Σ(不足+超量)，再固定此值 min Σ肥料重量，兩階段均有完整模型及憑證。各限制等權，跨期重疊會重複計入指標；逐列 balances 顯示偏差。

`prescription_authorized=true` 只對原區間、未取整、連續模型、外部核准前提有效。不代表田間效果經驗證。放寬診斷永遠 false。診斷偏差不是毒性或產量風險的量化；不得由 LLM 根據偏差自行宣稱安全。

狀態：OPTIMAL、INFEASIBLE、UNBOUNDED、LIMIT_REACHED、NUMERICAL_FAILURE、SOLVER_FAILURE、VERIFICATION_FAILED，以及輸入／證據阻擋狀態。只有 INFEASIBLE 觸發替代與放寬；不可行結果目前僅是求解器判定，沒有獨立 Farkas 憑證。

## 數學憑證

一般界限模型 min cᵀx, L≤Bx≤U, x≥0；對偶 max Lᵀy−Uᵀz, Bᵀ(y−z)≤c, y,z≥0。
實作標準型 Gx≤h 的非負乘數 w 對應 max −hᵀw，c+Gᵀw≥0；上界列 w=z、下界列 w=y。通用驗證器不匯入求解器，獨立重算全部條件。第二階段用兩個不等式固定第一階段偏差，不用任意 epsilon 混合目標。

預設 atol=1e-7、rtol=1e-9，回傳實際尺度門檻。NUMERICALLY_VERIFIED 僅表示浮點容許誤差內通過，不是嚴格形式化證明。MILP 不在此憑證範圍。
