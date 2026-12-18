# MathGenerator

版本 0.1.1 整合式題庫生成器：同一視窗切換 main mode / expansion。

## Windows 開發
- 已安裝 Python 3.10+（含 tkinter）；setup 不會下載 Python。
- 雙擊 setup.cmd：偵測 Python、修復 pip、寫入使用者 PATH、建立或沿用 .venv、安裝依賴、安裝缺少的 MiKTeX、啟用自動套件下載並試編譯 PDF。
- 不需要 PDF 時可在 CMD 執行 `setup.cmd -SkipLatex`。
- 重新啟動 PyCharm，將直譯器設定為 `.venv\Scripts\python.exe`。
- 若虛擬環境失效，舊環境會改名備份，不會刪除。
- 若使用者 PATH 已寫入但舊程式找不到指令，請重新啟動程式或登出登入。Machine PATH 仍可能有較高優先級的其他版本。

## 打包、版本及發布

1. 在 Windows 執行 `setup.cmd`（第一次需要建立環境）。
2. 執行 `build.cmd`，測試生成器與更新模組後打包 MathGenerator.exe 和 Updater.exe。
3. `dist/` 是可執行發行版；`release/` 會生成兩個檔案：
   - `MathGenerator-0.1.1-windows.zip`
   - `MathGenerator-0.1.1-windows.zip.sha256`
4. 到 https://github.com/ssonsuu/ssonsuu/releases/new ，選擇或建立標籤 `v0.1.1`，填入版本說明，將上述兩個檔案都上傳為 Release assets，發布正式版本，不勾選 prerelease。
5. 下一次更新先修改 `app_version.py` 中的 VERSION（例如 0.1.2），提交原始碼，重跑 build.cmd，再以相同版本的 `v0.1.2` 標籤發布新的兩個資產。不要只上傳 GitHub 自動產生的 Source code ZIP。

版本號由 app_version.py 統一控制，打包時自動產生 version.json 並產生 SHA-256。不要手動修改已發布的版本或 ZIP；若有修正應增加版本號。打包不再附帶專案內的私人 Preset JSON，避免公開或覆蓋使用者資料。前次 dist 保留在 build/stage-*/previous-dist。

## 更新功能

預設 GitHub 來源：`ssonsuu/ssonsuu`。主程式標題顯示目前版本，在「更新」選單可檢查更新、設定來源及啟動檢查、開啟 Releases。預設每次啟動時背景檢查正式版本；下載與安裝需另外確認。僅支援公開倉庫及正式 x.y.z 版本；判斷依數字版本，不會降級、不會安裝相同版本或 prerelease。PyCharm 模式可以檢查和開啟 Release，不會自動覆蓋原始碼。

發行版中的更新器會從 GitHub 下載 ZIP 及 SHA-256，核對檔案大小、雜湊、版本與 ZIP 內容，拒絕非白名單檔案。下載完成後先儲存設定並詢問題目清單是否可丟棄，再啟動獨立更新器；主程式結束後以同磁碟暫存區逐檔替換，保留完整舊程式檔案備份。新版執行內部自我檢查失敗或替換失敗時嘗試回復所有已替換檔案。成功後重新開啟。安裝資料夾需可寫，勿從 ZIP 內直接執行。

備份存於安裝目錄的 `_update_backups/`。如果斷電或程序被強制終止，或自動還原未完成，請關閉主程式及更新器，從適當備份資料夾複製原有程式檔回原安裝位置；manifest.json 記載原有檔名，如某檔在更新前不存在，請移除該新增檔。不要複製 manifest.json 到程式目錄。更新錯誤記錄在 `update-error.log`。備份目前不會自動刪除。下載的 ZIP 完成後會刪除；獨立更新器的暫存 EXE 可能留在系統 TEMP 資料夾，可在程式關閉後手動刪除。

SHA-256 是完整性驗證，不是獨立數位簽章；信任 GitHub 帳號與其 Release 發布者。程式不會向其他來源下載資產，也沒有內建私人倉庫憑證。

## 使用者資料

EXE 的設定、一般 Preset、出題 Preset、Domain/Distribution 庫和更新設定儲存在 `%APPDATA%\MathGenerator\`。第一次執行會從 EXE 旁複製尚未存在的舊資料，保留原檔，之後不覆寫既有 AppData 資料。不同 EXE 安裝位置共用這個 Windows 使用者資料夾。PyCharm 開發環境則維持專案旁 JSON。題目清單本身仍不自動保存；請先輸出 PDF、複製 LaTeX 或儲存出題 Preset。EXE 不需要 Python；PDF 仍需 MiKTeX。

## GitHub 開發同步

不同電腦請使用 Git pull / commit / push 同步原始碼。將打包資產放在 GitHub Releases，不需提交 EXE、.venv 或 release/ 到 Git。更新功能僅下載公開 Releases，不等同 git pull，也不會自動發布版本。

## 測試

`python smoke_test.py` 驗證原有生成器；`python test_update.py` 驗證更新協定、模擬下載、備份／回復、ZIP 限制、資料遷移及發布包。測試使用替代 EXE 內容和本地模擬資料，不代表 Windows 上的真實 EXE 安裝流程已通過。

## 固定數字佔位符（單題）
在佔位符表格新增 c，類型選「固定數字（單題）」，集合例如 `2,3,4,5`。模板 `(x+c)(x-c)` 的兩個 c 在同一題使用相同抽樣值；下一題重新抽樣。任意非保留英文字母皆可設定，`*` 仍是普通數字，`s` 保留為正負運算符。固定數字設定隨 Preset、出題 Preset 及自動記憶保存。展開式生成器也支援此類型。

## PDF 排版

ISO B4（250 × 353 mm），直向，12pt，左右各 8 題，每頁最多 16 題。相鄰題目起始位置間距 4 cm，四周邊距 1.27 cm，右欄內縮 1 cm。每欄最後一題保留作答空間。

## 模式切換
主程式 `question_generator_v18.py` 的「生成模式」可切換 main mode / expansion。展開模式可選原式、展開式、原式＝展開式；選項只影響新生成題目。共用題目區、參數及 Preset，可混合兩模式的批次。舊 Preset 預設為 main mode。舊獨立展開設定 JSON 不會自動遷移。`expansion_generator.py` 保留為相容入口，不再單獨打包。

## Domain / Distribution
- 佔位符表格可直接輸入區間 `[1,10]`、`(1,10]`、整數集合 `{2,3,5}`，或複合式 `([-10,10] - {0}) & [-5,5]`。`|` 聯集、`&` 交集、`-` 差集；交集優先，聯集與差集同級左結合。區間只取整數；舊分數選項與逗號分隔有理數仍支援。
- Domain 管理與 Distribution 管理可分別命名、儲存、刪除，佔位符可任意搭配。編輯佔位符時可預覽正規化機率（前 100 個值）。使用中的設定若刪除後無效會被拒絕。
- 五種基礎權重：uniform、power（a、mu、p）、divisor、prime_factor、distinct_prime（p、zero_weight）。負整數取絕對值，零採指定權重；非整數僅支援 uniform / power。預設 uniform。數論函數限絕對值 10^9 以下；新 Domain Parser 整數端點限 10^12，集合最多 100000 元素。
- 加權獨立抽樣使用正規化機率；均衡抽樣沿用每題重置、每符號獨立的抽樣袋。可用小整數比例時精確分配，否則以至少 1000 格的袋近似，極小權重可能未分配格數。固定數字每題只抽一次。
- 命名庫分別存於設定 JSON 的 domain_library / distribution_library，Preset 與出題 Preset 內也儲存完整快照，不依賴外部庫檔案。舊版兩欄佔位符自動視為 uniform。

### 等號模板
Main mode 與 Expansion 支援最外層 `=`（例如 `ax+b=c`、`(x+c)^2=c^2+2cx+x^2`），亦可輸入連續等號。固定數字在整題共用同一抽樣值。Expansion 分別展開各側，不求解或判斷等式真假；若選擇「原式＝展開式」且模板含等號，使用長箭頭區隔原式及展開結果。等號不可放在括號、分數或指數內。

### 偽隨機整題去重

偽隨機模式會比較最終輸出的 LaTeX（忽略外部排版包裝與空白），排除本批及目前題目區已存在的題目。Main mode、Expansion 三種輸出及出題 Preset 重建均適用。真隨機模式仍允許重複。刪除或清空題目後，相應題目可以再次生成。這不是代數等價判定，例如 `2+3` 與 `3+2` 仍視為不同題。若連續 1000 次抽樣都重複，整批取消並提示減少題數或擴大數字域；此限制不是對所有可能題目的窮舉證明。去重可能改變原始權重的實際分布，固定 Seed 在相同既有題目與設定下仍可重現。

## Context（v0.1.1）
- 主介面最上方新增單行 Context；預設空白、左對齊、12pt。PDF 第一頁兩欄上方顯示，第二頁起保持原版面。空白不佔高度。
- PDF 預覽和輸出讀取目前 Context，複製 LaTeX 仍僅複製題目式子。一般 Preset 與被動記憶保存 Context；既有出題 Preset 仍可載入，Context 為整份題本的獨立欄位，出題 Preset 不自動套用它。
- Context 為純文字，不執行 LaTeX 指令；較長文字自動換行，超過 2cm 高度或無法換行的文字過長時提示縮短，以保持 8+8 題及 4cm 題距。
- ASCII 使用原本 pdfLaTeX；中文與非 ASCII 文字改用 XeLaTeX/fontspec。MiKTeX 通常已附 XeLaTeX；需 Windows 微軟正黑體、細明體或 Noto Sans CJK TC，並允許安裝缺少的 LaTeX 套件。
