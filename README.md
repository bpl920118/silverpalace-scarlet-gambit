# Scarlet Gambit Dataset（紅藤秘弈高難度策略與數據集）

《白銀之城》紅藤秘弈（Scarlet Gambit）高難度（IV–VIII）策略邏輯、道具字典、底層規則與點擊級決策數據集。

## 專案目標

- 以系統化實戰迭代方式完成紅薔薇 I–VIII（後續擴充阿芙、勞倫），沉澱出**穩定大勝**的高難度策略邏輯與結構化數據集。
- 提供給開源專案 [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto)（目前支援前三個難度）實作 IV–VIII 高難度模組，並支援繁體中文介面。

## 核心原則

1. **穩定大勝**：優先墊高保底牌型下限（籌碼類情報員、雙料／煙熏拉格），不賭大牌，後段回合 `margin` 以 `+30%` 以上為驗收目標。
2. **資料誠信**：只寫入實測或已記錄數據，缺失欄位一律標 `null` 或 `TBD`，不以推測填補；決策品質與結果分開標註（反結果主義）。
3. **腳本友善**：所有道具效果、房間詞條、決策規則皆採機器可讀的 JSON／JSONL 格式，方便直接導入自動化腳本與算分模擬器。

## 目錄結構

```text
scarlet-gambit-dataset/
├── README.md
├── data/
│   ├── items.json                 # 情報員／拉格／印章／消耗品完整字典
│   ├── rules.json                 # 基礎牌型、牌庫與各廳房間詞條
│   ├── runs/
│   │   └── red_rose_summary.json  # 紅薔薇 I–VIII 戰績總表
│   └── logs/                      # 點擊級原始 LOG（JSONL，每局一檔）
│       └── .gitkeep
├── schemas/
│   └── click_log.schema.json      # 點擊級 LOG 欄位規格（v3.1）
├── strategy/
│   └── v3.1.md                    # 現行策略規格與決策偽代碼
└── assets/
    └── screenshots/               # 結算與繁體 UI 辨識模板截圖
        └── .gitkeep
```

## 驗收標準

- 紅薔薇 I–VIII 全難度通關，後段回合 `margin` 穩定朝 `+30%` 推進。
- 情報並行帳本全程校準差額為 `0`（異常需標記 `anomaly`）。
- 腳本依據本庫數據與策略邏輯複現 I–VIII 勝率與 `margin` 達標。
