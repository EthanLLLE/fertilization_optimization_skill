# 土壤施肥計算與獨立驗證

## 授權

本專案採用 [MIT License](LICENSE)，著作權標示為 Copyright (c) 2026 EthanLLLE。

v2 接收外部 SQL／RAG 核准規則，提供分期／全期 LP、替代肥料與最小違反量診斷，強制驗證原始－對偶憑證。只有必要檢查通過的原區間未取整解可取得 `prescription_authorized=true`；不等於田間效果已證明。舊格式仍僅供稽核。

新版契約、發布條件與完整範例見 [MAIAGENT_INTEGRATION.md](MAIAGENT_INTEGRATION.md)。

## 本地執行

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-validation.txt
.venv/bin/python -m pytest tests -q
.venv/bin/python scripts/fertilizer_calculator.py --input input.json --format json
```

既有 `.venv` 已完成測試。安裝指令供重建環境，沒有宣稱在新環境執行過。

LP 合成輸入（不是農藝建議）：

```json
{"optimization_model":{"products":[{"name":"synthetic-N","n":0.5,"p2o5":0,"k2o":0}],"constraints":{"n":{"lower":10,"upper":10,"unit":"kg/ha","basis":"N","period":"synthetic","source":"synthetic test only","location":"example"}}}}
```

預期 objective=20 kg/ha；數值 checks 通過，agronomy=REQUIRES_EXPERT_REVIEW。所有 fraction 必須明列，不能用百分數 50 取代 0.5。約束的 source 等文字不代表已核准來源。

## 獨立驗證

將 scripts 加入 Python import path 後呼叫 `validate_fertilizer.validate_solution(model, result)`；不會再呼叫 linprog。`validate_input` 檢查模型，`validate_legacy_input` 與 `validate_legacy_result` 檢查原流程。結果提供 status/checks/completed/not_completed。每項 PASS 只對該檢查有效。

MaiAgent 可將 scripts 整個目錄部署並維持同層 imports，指定 CLI 執行上述命令；平台若無 SciPy，數學驗證器本身仍可執行，LP 回傳 NOT_SOLVED。未確認平台是否允許 pip 或執行外部服務，請先在實際環境跑相同測試及合成 JSON smoke test。發布端必須要求 prescription_authorized=true，不能只檢查 OPTIMAL；v2 要求由受控外部系統提供已核准規則，不能直接信任使用者自填核准紀錄。

詳見 VALIDATION_REPORT.md。原始程式與修正前後測試輸出保留 audit/，請勿將原始快照作為執行入口。
