# 财务报告识别系统

本项目用于递归扫描目录下的财务文件并输出结构化结果。

当前支持两种输入模式：
- `txt`：处理文本账单和票据块文本
- `image`：处理票据/发票截图图片，并通过 Tesseract OCR 转成结构化结果

## 网页版界面

推荐直接双击根目录下的：

```text
打开网页版财务识别.bat
```

双击后会保留一个状态窗口，用来显示运行状态、访问地址和错误提示。
关闭这个状态窗口时，网页版服务也会一起停止。
如果状态窗口提示服务已运行，请保持该窗口开启后再使用网页。

兼容保留的旧入口：

```text
启动网页版界面.bat
```

也可以继续使用命令行方式启动：

```bash
python launch_web_ui.py
```

默认访问地址：

```text
http://127.0.0.1:5050/
```

网页版已支持：
- 多文件上传
- 整个文件夹导入
- 自动识别文本 / 图片模式
- 结果表格预览与最近一次识别结果面板
- 不需要手动填写本地路径
- 启动后自动打开浏览器，并保留状态窗口便于排错

## 桌面界面

可以直接启动本地 GUI：

```bash
python launch_gui.py
```

也可以直接双击根目录下的：

```text
启动财务识别界面.bat
```

如果你的系统已经关联 `.pyw`，也可以直接运行：

```text
launch_gui.pyw
```

界面支持：
- 选择输入目录、输出目录、规则配置
- 切换文本模式 / 图片模式
- 指定 `tesseract.exe`
- 运行后查看统计结果与日志
- 一键打开结果目录

## 文本模式

```bash
python main.py --input E:\账单目录
```

## 图片模式

```bash
python main.py --input E:\图片目录 --input-mode image
```

如果 `tesseract.exe` 不在系统 `PATH` 中，可以显式指定：

```bash
python main.py --input E:\图片目录 --input-mode image --tesseract-cmd C:\Program Files\Tesseract-OCR\tesseract.exe
```

## 输出内容

- `bill_details.csv`
- `bill_details.xlsx`
- `daily_summary.csv`
- `daily_summary.xlsx`
- `duplicate_candidates.csv`
- `parse_errors.csv`
- `run_log.txt`
- `ocr_texts.csv`：仅图片模式下生成

## 测试

```bash
python -m unittest discover -s tests -v
```
