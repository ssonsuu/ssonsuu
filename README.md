# MathGenerator

V18 整合式題庫生成器：同一視窗切換 main mode / expansion。

## Windows 開發
- 已安裝 Python 3.10+（含 tkinter）；setup 不會下載 Python。
- 雙擊 setup.cmd：偵測 Python、修復 pip、寫入使用者 PATH、建立或沿用 .venv、安裝依賴、安裝缺少的 MiKTeX、啟用自動套件下載並試編譯 PDF。
- 不需要 PDF 時可在 CMD 執行 `setup.cmd -SkipLatex`。
- 重新啟動 PyCharm，將直譯器設定為 `.venv\Scripts\python.exe`。
- 若虛擬環境失效，舊環境會改名備份，不會刪除。
- 若使用者 PATH 已寫入但舊程式找不到指令，請重新啟動程式或登出登入。Machine PATH 仍可能有較高優先級的其他版本。

## 打包
雙擊 build.cmd。使用專案 .venv 安裝 PyInstaller，檢查依賴、執行 smoke_test.py，再打包 MathGenerator.exe。成功後才更新 dist；舊 dist 保留於 build/stage-*/previous-dist。release 內會生成具時間戳的 ZIP。

打包會複製存在的題型及出題 Preset JSON；發布前請確認沒有私人資料。舊 dist 內的個人設定不會自動加入發行包。

## 使用者
發行 ZIP 內含一個 EXE 及獨立 MiKTeX 安裝腳本。EXE 不需 Python，但 PDF 仍需 LaTeX。設定與 Preset 寫在 EXE 旁，請放在可寫入目錄。

## GitHub
提交源碼、安裝與打包腳本、共用 Preset。忽略 .venv、build、dist、release 與個人記憶。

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
