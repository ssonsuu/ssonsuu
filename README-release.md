# MathGenerator Windows 發行版

解壓完整 ZIP 至可寫入的資料夾。雙擊 MathGenerator.exe，在生成模式選擇 main mode 或 expansion。不需要 Python；PDF 功能需要 pdflatex，雙擊 install_miktex.cmd 可安裝或檢查 MiKTeX。

## 更新
主程式「更新」選單可檢查版本及設定 GitHub 來源（預設 ssonsuu/ssonsuu）。首次啟動預設檢查；需確認才會下載安裝。請保留 Updater.exe 和 version.json。更新前先輸出或保存需要的題目。更新成功後自動重啟；替換失敗會嘗試還原，舊程式檔備份位於 _update_backups，錯誤記錄在 update-error.log。

使用者資料：%APPDATA%\MathGenerator\。若原先 EXE 旁有設定與 Preset，第一次會複製不存在的資料檔，不覆蓋既有資料，也不移除舊檔。更新不會替換使用者 JSON。

若更新中意外斷電，先關閉主程式與更新器，再從 _update_backups 最新適用備份取回原有的程式檔案；manifest.json 列出原本存在的檔名，非原有的新增檔可刪除。也可重新解壓舊版 ZIP 到新資料夾。個人設定仍在 AppData。

## v0.1.1 Context
第一頁兩欄上方可新增 Context，左對齊 12pt。中文需要 XeLaTeX/fontspec 及微軟正黑體、細明體或 Noto Sans CJK TC；空白保持原版面。

## v0.1.2 背面答案
預覽和 PDF 輸出預設包含背面答案，可按「輸出答案」按鈕開關。請選擇雙面列印、長邊翻頁；背面與正面閱讀順序相同，答案本身加底線，題號不加底線。

## v0.1.4 Context
最多三行，Enter 手動換行，保留空白行及空格。預留行數 0=自動、1–3=最少保留指定行數；過長文字需手動換行。

## v0.1.5 答案頁題號
每張答案頁題號從 1 開始；最後一頁不足 16 題時依實際題數編號。

## v0.1.6 固定映射
新增「固定映射」佔位符類型，可以依固定數字或其他固定映射的值，使用公式計算同題的固定數值（例如 b=2*a、c=a^2）。來源先設為固定數字；映射不另設 Domain/Distribution。支援連鎖映射、精確分數、兩種出題模式及答案。設定隨 Preset 和自動記憶保存。

## v0.1.8 錯誤修正
修正零底數指數的實數答案及定義域；無法可靠判定的變數指數顯示 Unable to evaluate。固定映射拒絕不合法的小數或相鄰數字，保留正常隱含乘法。

## v0.1.9 配方法模式
新增一元二次、三次多項式配方法：題目保留抽樣後原式，答案為 a(x-h)^2+k 或 a(x-h)^3+p(x-h)+k。支援因式、括號、有理係數、佔位符及既有出題 Preset。展開後若不是二次或三次，或含變數分母等不合法式子，會提示錯誤。
