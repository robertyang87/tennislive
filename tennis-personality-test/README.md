# 你是哪种网球人格？

网球时差 · 小红书 Builder Hub 娱乐测试。答题后能查看人格、生成双打邀请卡，或手动选择球友测得的人格生成双人卡。无需后端，不读通讯录，不保存答题记录。音乐默认关闭。

## 漫画卡面

11 位球星使用 AI 生成的漫画肖像。双球员人格可手动切换卡面，不影响计分。双人卡分别采用双方选定的肖像，选中同一人则共用一张。首页、结果页与分享卡使用小红书「网球时差」账号的满版头像原图，来自 `assets/logo/brand/account/avatar-ballfill-1024.png`，仅做圆形显示。

## 本地使用

从此目录运行 `node test.cjs` 和 `python3 build.py`。只需要 Node.js 和 Python 3 标准库。直接打开 `src/index.html` 可调试，构建后有两个用途不同的产物。

- `dist/Tennis-Manga-1.0.2.html` 是单文件浏览器预览，内嵌图片、音乐、样式和脚本，不能作为创服入口提交。
- `dist/Tennis-Manga-1.0.2.zip` 是小红书候选包，使用外部经典脚本。入口在根目录，静态资源随包，无需在线拉取。音乐源文件只在本地开发时使用，构建时转为内存音频。模拟器和真机仍需验证音频来源策略。

`src/tokens.css` 由仓库 `src/tennislive/design_tokens.py` 的 `tokens_css(default="dark")` 导出。构建不会安装 CLI、上传或发起审核。详见 [审查及发布清单](REVIEW.md) 和 [原始任务](CODEX_BRIEF.md)。
