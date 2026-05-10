from __future__ import annotations

import argparse
from pathlib import Path

from financial_report_system.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="财务报告识别系统")
    parser.add_argument("--input", required=True, help="需要扫描的输入目录")
    parser.add_argument(
        "--output-root",
        help="输出根目录，默认在输入目录下创建结果文件夹",
    )
    parser.add_argument(
        "--config",
        help="自定义规则配置 JSON 文件路径，默认使用内置配置",
    )
    parser.add_argument(
        "--input-mode",
        choices=("txt", "image"),
        default="txt",
        help="输入模式：txt 表示处理文本文件，image 表示处理图片文件",
    )
    parser.add_argument(
        "--tesseract-cmd",
        help="可选的 tesseract.exe 路径，仅在 image 模式下使用",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    result = run_pipeline(
        input_dir=Path(args.input),
        output_root=Path(args.output_root) if args.output_root else None,
        config_path=Path(args.config) if args.config else None,
        input_mode=args.input_mode,
        tesseract_cmd=args.tesseract_cmd,
    )

    print(f"输出目录: {result.output_dir}")
    print(f"扫描文件数: {result.scanned_files}")
    print(f"成功记录数: {result.success_records}")
    print(f"失败记录数: {result.failed_records}")
    print(f"疑似重复数: {result.duplicate_records}")


if __name__ == "__main__":
    main()
