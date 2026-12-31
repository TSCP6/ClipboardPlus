# ClipboardPlus：Win11 风格的分类剪贴板

用 Python + PySide6 + [PySide6-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets) 自研的剪贴板，替换 Windows 自带的 Win+V：

- 外观接近系统剪贴板：圆角卡片、跟随系统深浅色、弹出在光标附近
- 复制时自动分到 **图片 / 文字 / 代码 / 链接**，**全部** 页汇总这四个分类
- 新建收藏夹默认永久保存。创建时可取消勾选「永久保存此分类」，也可右键分类改为临时。
- 单条内容可 **永久保存**（📌）
- 每条内容可加 **备注**，卡片底部显示，搜索时也能搜到
- **清空当前分组** / **清空全部分组**（永久分类与 📌 条目不受影响）
- **只有电脑重启（或注销重新登录）后才清空** 非永久内容；退出再打开程序不会丢

## 安装

双击 `install.bat`，它会：

1. 在项目目录创建 `.venv` 并安装依赖（需要 Python 3.11+）
2. 如果 CopyQ（旧版方案）正在运行：询问是否导入其中的文本历史（含备注、永久标记、自建分类），然后退出 CopyQ 并关闭其自启
3. 关闭系统剪贴板历史、释放系统对 Win+V 的占用（原注册表值备份在 `registry-backup.json`）
4. 写入开机自启（`HKCU\...\Run\ClipboardPlus`）
5. 启动 ClipboardPlus（托盘里出现蓝色剪贴板图标）

> ⚠️ 迁移前 **不要先退出 CopyQ**：旧版脚本会在 CopyQ 启动时清空临时内容。

手动运行：`.venv\Scripts\pythonw.exe run.pyw`（手动启动会立即弹出窗口；加 `--autostart` 则只进托盘）。

### 打包成 exe（推荐）

装好后再双击 `build.bat`，生成 `dist\ClipboardPlus\ClipboardPlus.exe`（约 85 MB），并且：

- 在桌面和开始菜单创建「ClipboardPlus」快捷方式，关闭后双击即可重新打开
- 开机自启改为指向 exe
- 程序已在运行时再双击，只会弹出窗口，不会多开

改了源码后重新运行 `build.bat` 即可。exe 只依赖 `dist\ClipboardPlus` 整个文件夹；如果移动它，打开一次 exe 会自动更新自启路径，桌面快捷方式需要重新运行 `build.bat` 生成。

## 使用

**最近复制的内容排在最前面。** 「全部」、单个分类和搜索结果都按最近复制时间倒序排列。永久保存、取消永久保存和从历史粘贴都会保留原来的位置。重新复制同一内容时，它会回到所在分类的顶部，同一分类只保留一份。

分类栏从左到右依次是 **全部 ▾　自建分类（收藏夹）　☰　＋**。

- 点「全部」按钮内的下拉箭头选择图片、文字、代码或链接。选中后，按钮显示当前分类名，点文字即可回到「全部」。
- 收藏夹按原有顺序排列，可用滚轮或左右箭头横向滚动。新建后自动切换到该收藏夹，从「复制到分类」里新建也一样。
- 点右侧 ☰ 可直接跳到任意分类，点 ＋ 新建分类。搜索和「清空本组」都针对当前分类，清空范围包括未匹配搜索词的条目。

| 操作 | 功能 |
|---|---|
| `Win+V` | 呼出 / 隐藏（被占用时自动改用 `Ctrl+Alt+V`，托盘提示中可见） |
| 直接打字 | 搜索内容和备注 |
| `↑` `↓` / `PgUp` `PgDn` | 选择 |
| `Enter` / 单击卡片 | 粘贴到原来的窗口 |
| `Ctrl+Tab` / `Ctrl+Shift+Tab`（或 `Ctrl+PgDn/PgUp`，搜索框为空时 `Ctrl+→/←`） | 按「全部 → 自建分类 → 内置分类」正向或反向循环 |
| `Ctrl+P` | 永久保存 / 取消（📌） |
| `Ctrl+E` | 编辑备注 |
| `Ctrl+S` | 复制到自建分类（可在弹窗里新建） |
| `Ctrl+Shift+N` | 新建分类（默认永久保存） |
| `Delete`（搜索框为空时） | 删除选中条目 |
| `Ctrl+Shift+Delete` | 清空当前分组 |
| `Esc` | 先清空搜索，再按一次关闭 |

- **卡片右键 / 悬停时的 `⋯`**：粘贴、永久保存、编辑备注、复制到分类、删除
- **分类标签右键**：设为永久/临时、重命名、清空此分组、删除分类（内置分类不能改名和删除）
- **右上角 `⋯`**：新建分类、清空当前分组、清空全部分组、开机自启开关、退出
- **托盘图标**：单击打开；右键菜单有开机自启、打开数据文件夹、退出

## 保存规则

| 内容 | 退出再打开程序 | 重启电脑后 |
|---|---|---|
| 永久分类里的内容 | 保留 | 保留 |
| 📌 永久保存的条目 | 保留 | 保留 |
| 其它内容 | 保留 | 清空 |

- 每个分类最多 300 条，超出时删除最旧的未 📌 条目
- 重启判定 = 登录会话 ID + 系统启动时间，开启「快速启动」的关机也能识别
- 密码管理器标记为「不记录」的内容不会被保存

## 数据位置

`%APPDATA%\ClipboardPlus\`：`data.db`（SQLite）、`images\*.png`、`log.txt`（出问题时先看这里）

## 自定义

- **代码识别规则**：`clipboardplus\classifier.py`（打分 ≥2 判为代码）
- **每分类上限**：`clipboardplus\storage.py` 中的 `DEFAULT_LIMIT`
- **快捷键**：`clipboardplus\hotkey.py` 中的 `CANDIDATES`
- **颜色/字体**：`clipboardplus\ui\style.py`

## 卸载 / 还原

- `uninstall.bat`：停止程序并移除开机自启（数据保留）
- `restore-win-v.bat`：还原系统 Win+V 与剪贴板历史（同时停止 ClipboardPlus）

## 开发

```
.venv\Scripts\python.exe -m pip install pytest
.venv\Scripts\python.exe -m pytest
```

## 文件

```
ClipboardPlus\
├─ install.bat / install.ps1         安装、迁移、自启
├─ uninstall.bat / uninstall.ps1     卸载（保留数据）
├─ restore-win-v.bat / .ps1          还原系统 Win+V
├─ run.pyw                           入口（无控制台）
├─ clipboardplus\
│  ├─ app.py          单实例、托盘、重启清空、粘贴流程
│  ├─ storage.py      SQLite 存储
│  ├─ classifier.py   链接/代码/文字识别
│  ├─ monitor.py      剪贴板监听
│  ├─ hotkey.py       全局快捷键
│  ├─ paster.py       还原焦点并粘贴
│  ├─ session.py      重启判定、开机自启
│  ├─ import_copyq.py 从 CopyQ 迁移
│  └─ ui\             窗口、分类栏、卡片、对话框
├─ packaging\make_icon.py            打包图标生成脚本
└─ tests\                            自动化测试
```
