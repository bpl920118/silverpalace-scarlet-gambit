# silverpalace-scarlet-gambit

《白銀之城》紅藤秘弈（Scarlet Gambit）繁體中文實機數據集、算分驗證工具與策略筆記。

> 歡迎同好直接開 **Issue** 一起補充缺少的道具原文、房間詞條或通關心得（不需要會寫程式）。

## 目前進度

- **紅薔薇**：I–VIII 全通（8/8），I–IV 重打完成、V–VIII 持續補齊中。
- **實機對拍**：已收錄難度 IV 實機 8 手單元測試（`tests/real_game_tests.json`），`tools/checksum.py` 全數零誤差通過。

## 目錄結構

```text
silverpalace-scarlet-gambit/
├── data/
│   ├── items.json                 # 知情者／拉格／火漆印章／消耗品實測字典
│   ├── rules.json                 # 底層規則、花色與紅薔薇 I–VIII 目標曲線
│   └── runs/red_rose_summary.json # 紅薔薇 I–VIII 戰績總表
├── tools/
│   ├── scorer.py                  # 決定性算分器（直讀 data/rules.json 與 items.json）
│   ├── checksum.py                # 牌庫／情報／得分對拍腳本
│   └── policy_v3_3.py             # 決定性策略參考實作
├── tests/
│   └── real_game_tests.json       # 8 手實機零誤差對拍測試集
├── schemas/
│   └── click_log.schema.json      # 決策紀錄欄位規格
└── strategy/                      # 策略筆記（v3.1 / v3.2）
```

## 快速驗證

```bash
python tools/checksum.py --run tests/real_game_tests.json
python tools/policy_v3_3.py
```

## 歡迎一起補充

- 補齊 `data/items.json` 中標記為 `null` 的知情者價格與效果原文
- 補齊紅薔薇 II / III / V / VI / VII 缺漏的逐輪目標曲線與詞條（或阿芙、勞倫資料）
