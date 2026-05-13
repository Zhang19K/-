from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from PIL import Image

from financial_report_system.ocr_engine import ImageOCRResult, OCRColumnResult, ensure_tesseract_available
from financial_report_system.pipeline import run_pipeline


class PipelineTests(unittest.TestCase):
    def test_pipeline_supports_mixed_block_and_line_formats(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            nested_dir = input_dir / "nested"
            output_root = root / "output"
            nested_dir.mkdir(parents=True)
            output_root.mkdir(parents=True)

            (input_dir / "invoice.txt").write_text(
                "\n".join(
                    [
                        "办公用品发票",
                        "发票号码：BGFP20240615001",
                        "日期：2024-06-15",
                        "金额：892.30",
                        "项目：办公设备采购",
                        "备注：购买一台打印机和墨盒",
                        "",
                        "餐饮发票",
                        "发票号码：CYFP20240616002",
                        "日期：2024-06-16",
                        "金额：428.50",
                        "项目：员工午餐",
                        "备注：部门聚餐15人",
                    ]
                ),
                encoding="utf-8",
            )
            (nested_dir / "line.txt").write_text(
                "\n".join(
                    [
                        "2026-05-10 工资 收入 5000",
                        "2026/05/10 餐饮 支出 35.50",
                        "2026年05月10日 手续费 2",
                        "2026-05-10 餐饮 支出 35.50",
                        "2026-05-11 报销 88.00",
                        "无效记录",
                    ]
                ),
                encoding="utf-8",
            )

            result = run_pipeline(input_dir=input_dir, output_root=output_root)

            details_df = pd.read_csv(result.output_dir / "bill_details.csv")
            summary_df = pd.read_csv(result.output_dir / "daily_summary.csv")
            duplicate_df = pd.read_csv(result.output_dir / "duplicate_candidates.csv")
            error_df = pd.read_csv(result.output_dir / "parse_errors.csv")

            self.assertEqual(result.scanned_files, 2)
            self.assertEqual(len(details_df), 7)
            self.assertEqual(len(duplicate_df), 2)
            self.assertEqual(len(error_df), 1)

            block_row = details_df.loc[details_df["invoice_number"] == "BGFP20240615001"].iloc[0]
            self.assertEqual(block_row["record_format"], "block")
            self.assertEqual(block_row["source_type"], "text")
            self.assertEqual(block_row["category"], "办公")
            self.assertEqual(block_row["description"], "办公设备采购")
            self.assertEqual(float(block_row["amount"]), -892.30)

            may_10 = summary_df.loc[summary_df["日期"] == "2026-05-10"].iloc[0]
            self.assertEqual(float(may_10["收入总额"]), 5000.00)
            self.assertEqual(float(may_10["支出总额"]), 73.00)
            self.assertEqual(float(may_10["净额"]), 4927.00)
            self.assertEqual(int(may_10["总笔数"]), 4)

    def test_pipeline_marks_missing_optional_fields_for_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)

            (input_dir / "partial.txt").write_text(
                "\n".join(
                    [
                        "交通发票",
                        "日期：2024-06-20",
                        "金额：68.00",
                    ]
                ),
                encoding="utf-8",
            )

            result = run_pipeline(input_dir=input_dir)
            details_df = pd.read_csv(result.output_dir / "bill_details.csv")

            self.assertEqual(result.success_records, 1)
            row = details_df.iloc[0]
            self.assertEqual(row["record_format"], "block")
            self.assertEqual(row["description"], "交通发票")
            self.assertIn("invoice_number", row["missing_fields"])
            self.assertIn("project", row["missing_fields"])
            self.assertIn("remark", row["missing_fields"])

    def test_pipeline_reads_gbk_line_txt_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)

            content = "2026-05-12 办公 支出 10"
            with (input_dir / "gbk.txt").open("w", encoding="gbk") as handle:
                handle.write(content)

            result = run_pipeline(input_dir=input_dir)
            details_df = pd.read_csv(result.output_dir / "bill_details.csv")

            self.assertEqual(result.scanned_files, 1)
            self.assertEqual(len(details_df), 1)
            self.assertEqual(details_df.loc[0, "category"], "办公")
            self.assertEqual(float(details_df.loc[0, "amount"]), -10.0)

    def test_pipeline_reports_block_level_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)

            (input_dir / "invalid_block.txt").write_text(
                "\n".join(
                    [
                        "办公用品发票",
                        "发票号码：BGFP20240615001",
                        "项目：办公设备采购",
                        "备注：购买一台打印机和墨盒",
                    ]
                ),
                encoding="utf-8",
            )

            result = run_pipeline(input_dir=input_dir)
            error_df = pd.read_csv(result.output_dir / "parse_errors.csv")

            self.assertEqual(result.success_records, 0)
            self.assertEqual(len(error_df), 1)
            self.assertEqual(error_df.loc[0, "record_format"], "block")
            self.assertIn("关键字段", error_df.loc[0, "reason"])

    def test_pipeline_ignores_previous_output_directories(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            output_dir = input_dir / "识别结果_20260510_000000"
            input_dir.mkdir(parents=True)
            output_dir.mkdir(parents=True)

            (input_dir / "valid.txt").write_text("2026-05-12 办公 支出 10", encoding="utf-8")
            (output_dir / "run_log.txt").write_text("should be ignored", encoding="utf-8")

            result = run_pipeline(input_dir=input_dir)

            self.assertEqual(result.scanned_files, 1)
            self.assertEqual(result.success_records, 1)

    def test_image_mode_requires_chi_sim_language(self) -> None:
        with patch("financial_report_system.ocr_engine.pytesseract.get_tesseract_version", return_value="5.5.0"), patch(
            "financial_report_system.ocr_engine.pytesseract.get_languages",
            return_value=["eng", "osd"],
        ):
            with self.assertRaisesRegex(RuntimeError, "chi_sim"):
                ensure_tesseract_available(tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe")

    def test_image_mode_exports_multiple_records_from_one_image(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)
            Image.new("RGB", (120, 80), "white").save(input_dir / "invoice.png")

            ocr_text = "\n".join(
                [
                    "发票号码 CLFP20240618001",
                    "日期 2024-06-15",
                    "金额 860.00",
                    "项目 交通费",
                    "备注 北京至上海高铁二等座",
                    "发票号码 CLFP20240618002",
                    "日期 2024-06-17",
                    "金额 450.00",
                    "项目 餐饮费",
                    "备注 上海项目会议工作餐",
                    "发票号码 CLFP20240618003",
                    "日期 2024-06-19",
                    "金额 320.00",
                    "项目 市内交通费",
                    "备注 上海地铁+出租车往返机场",
                ]
            )

            with patch(
                "financial_report_system.pipeline.ensure_tesseract_available",
                return_value=("5.5.0", ["chi_sim", "eng", "osd"]),
            ), patch(
                "financial_report_system.pipeline.extract_image_ocr_result",
                return_value=ImageOCRResult(
                    layout_mode="single_column",
                    columns=[
                        OCRColumnResult(
                            column_name="full_image",
                            text=ocr_text,
                            strategy_name="adaptive_threshold_psm6",
                            score=100,
                            ocr_config="--psm 6",
                        )
                    ],
                ),
            ):
                result = run_pipeline(input_dir=input_dir, input_mode="image")

            details_df = pd.read_csv(result.output_dir / "bill_details.csv")
            summary_df = pd.read_csv(result.output_dir / "daily_summary.csv")
            ocr_df = pd.read_csv(result.output_dir / "ocr_texts.csv")

            self.assertEqual(result.scanned_files, 1)
            self.assertEqual(result.success_records, 3)
            self.assertEqual(result.failed_records, 0)
            self.assertEqual(len(details_df), 3)
            self.assertEqual(details_df.loc[0, "source_type"], "image")
            self.assertEqual(details_df.loc[0, "record_format"], "image_block")
            self.assertEqual(details_df.loc[0, "invoice_number"], "CLFP20240618001")
            self.assertEqual(details_df.loc[0, "category"], "交通")
            self.assertEqual(details_df.loc[1, "category"], "餐饮")
            self.assertEqual(details_df.loc[2, "category"], "交通")
            self.assertEqual(float(summary_df["支出总额"].sum()), 1630.00)
            self.assertEqual(len(ocr_df), 1)
            self.assertEqual(ocr_df.loc[0, "ocr_engine"], "tesseract")
            self.assertEqual(ocr_df.loc[0, "layout_mode"], "single_column")
            self.assertEqual(ocr_df.loc[0, "column_name"], "full_image")

    def test_image_mode_uses_field_order_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)
            Image.new("RGB", (120, 80), "white").save(input_dir / "invoice.png")

            ocr_text = "\n".join(
                [
                    "发票号码 CLFP20240618001",
                    "日期 2024-06-15",
                    "金额 860.00",
                    "交通费",
                    "北京至上海高铁二等座",
                ]
            )

            with patch(
                "financial_report_system.pipeline.ensure_tesseract_available",
                return_value=("5.5.0", ["chi_sim", "eng", "osd"]),
            ), patch(
                "financial_report_system.pipeline.extract_image_ocr_result",
                return_value=ImageOCRResult(
                    layout_mode="single_column",
                    columns=[
                        OCRColumnResult(
                            column_name="full_image",
                            text=ocr_text,
                            strategy_name="original_psm6",
                            score=100,
                            ocr_config="--psm 6",
                        )
                    ],
                ),
            ):
                result = run_pipeline(input_dir=input_dir, input_mode="image")

            details_df = pd.read_csv(result.output_dir / "bill_details.csv")

            self.assertEqual(result.success_records, 1)
            self.assertEqual(details_df.loc[0, "project"], "交通费")
            self.assertEqual(details_df.loc[0, "remark"], "北京至上海高铁二等座")
            self.assertEqual(details_df.loc[0, "description"], "交通费")
            self.assertEqual(details_df.loc[0, "category"], "交通")

    def test_image_mode_reports_parse_errors_from_ocr_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)
            Image.new("RGB", (120, 80), "white").save(input_dir / "invoice.png")

            ocr_text = "\n".join(
                [
                    "发票号码 BGFP20240615001",
                    "备注 购买一台打印机和墨盒",
                ]
            )

            with patch(
                "financial_report_system.pipeline.ensure_tesseract_available",
                return_value=("5.5.0", ["chi_sim", "eng", "osd"]),
            ), patch(
                "financial_report_system.pipeline.extract_image_ocr_result",
                return_value=ImageOCRResult(
                    layout_mode="single_column",
                    columns=[
                        OCRColumnResult(
                            column_name="full_image",
                            text=ocr_text,
                            strategy_name="original_psm6",
                            score=100,
                            ocr_config="--psm 6",
                        )
                    ],
                ),
            ):
                result = run_pipeline(input_dir=input_dir, input_mode="image")

            error_df = pd.read_csv(result.output_dir / "parse_errors.csv")

            self.assertEqual(result.success_records, 0)
            self.assertEqual(result.failed_records, 1)
            self.assertEqual(error_df.loc[0, "source_type"], "image")
            self.assertEqual(error_df.loc[0, "record_format"], "image_block")
            self.assertIn("关键字段", error_df.loc[0, "reason"])

    def test_image_mode_cleans_realistic_ocr_noise_and_skips_noise_segment(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)
            Image.new("RGB", (120, 80), "white").save(input_dir / "invoice.png")

            ocr_text = "\n".join(
                [
                    "一",
                    "发 票 号 码 : CLFP20240618001.",
                    "日 期 : 2024-06-15.",
                    "金 额 : 860.00.",
                    "项 目 : 交 通 费",
                    "备 注 : 北 京 至 上 海 高 铁 二 等 座 |",
                    "发 票 号 码 : CLFP20240618002,",
                    "日 期 : 2024-06-17.",
                    "金 额 : 450.00.",
                    "TRA: 餐 饮 费 .",
                    "备 注 : 上 海 项 目 会 议 工 作 餐 .",
                    "发 票 号 码 : CLFP20240618003,",
                    "日 期 : 2024-06-19.",
                    "金 额 : 320.00.",
                    "项 目 : 市 内 交 通 费,",
                    "备 注 : 上 海 地 铁+ 出 租 车 往 返 机 场.",
                ]
            )

            with patch(
                "financial_report_system.pipeline.ensure_tesseract_available",
                return_value=("5.5.0", ["chi_sim", "eng", "osd"]),
            ), patch(
                "financial_report_system.pipeline.extract_image_ocr_result",
                return_value=ImageOCRResult(
                    layout_mode="single_column",
                    columns=[
                        OCRColumnResult(
                            column_name="full_image",
                            text=ocr_text,
                            strategy_name="sharpened_threshold_psm6",
                            score=100,
                            ocr_config="--psm 6",
                        )
                    ],
                ),
            ):
                result = run_pipeline(input_dir=input_dir, input_mode="image")

            details_df = pd.read_csv(result.output_dir / "bill_details.csv")
            error_df = pd.read_csv(result.output_dir / "parse_errors.csv")

            self.assertEqual(result.success_records, 3)
            self.assertEqual(result.failed_records, 0)
            self.assertEqual(len(error_df), 0)
            self.assertEqual(details_df.loc[0, "project"], "交通费")
            self.assertEqual(details_df.loc[0, "remark"], "北京至上海高铁二等座")
            self.assertEqual(details_df.loc[0, "category"], "交通")
            self.assertEqual(details_df.loc[1, "project"], "餐饮费")
            self.assertEqual(details_df.loc[1, "category"], "餐饮")
            self.assertEqual(details_df.loc[2, "project"], "市内交通费")
            self.assertEqual(details_df.loc[2, "remark"], "上海地铁+出租车往返机场")
            self.assertEqual(details_df.loc[2, "category"], "交通")
            self.assertIn(" | ", details_df.loc[0, "ocr_text"])
            self.assertNotIn("\n", details_df.loc[0, "ocr_text"])

    def test_image_mode_splits_two_column_ocr_results_in_left_then_right_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir(parents=True)
            Image.new("RGB", (900, 1200), "white").save(input_dir / "invoice.png")

            left_text = "\n".join(
                [
                    "发票号码 BGFP20240615001",
                    "日期 2024-06-15",
                    "金额 892.30",
                    "项目 办公设备采购",
                    "备注 购买一台打印机和墨盒",
                    "发票号码 CYFP20240616002",
                    "日期 2024-06-16",
                    "金额 428.50",
                    "项目 员工午餐",
                    "备注 部门聚餐15人",
                    "发票号码 JTFP20240617003",
                    "日期 2024-06-17",
                    "金额 156.80",
                    "项目 高铁票",
                    "备注 北京到上海出差",
                ]
            )
            right_text = "\n".join(
                [
                    "发票号码 CLFP20240618004",
                    "日期 2024-06-18",
                    "金额 1280.00",
                    "项目 住宿费",
                    "备注 上海酒店两晚",
                    "发票号码 BGFP20240619005",
                    "日期 2024-06-19",
                    "金额 235.60",
                    "项目 文具采购",
                    "备注 笔记本、签字笔、文件夹",
                    "发票号码 JTFP20240620006",
                    "日期 2024-06-20",
                    "金额 68.00",
                    "项目 出租车费",
                    "备注 机场到公司",
                ]
            )

            with patch(
                "financial_report_system.pipeline.ensure_tesseract_available",
                return_value=("5.5.0", ["chi_sim", "eng", "osd"]),
            ), patch(
                "financial_report_system.pipeline.extract_image_ocr_result",
                return_value=ImageOCRResult(
                    layout_mode="two_column",
                    columns=[
                        OCRColumnResult(
                            column_name="left_column",
                            text=left_text,
                            strategy_name="original_psm3",
                            score=120,
                            ocr_config="--psm 3",
                        ),
                        OCRColumnResult(
                            column_name="right_column",
                            text=right_text,
                            strategy_name="original_psm3",
                            score=118,
                            ocr_config="--psm 3",
                        ),
                    ],
                ),
            ):
                result = run_pipeline(input_dir=input_dir, input_mode="image")

            details_df = pd.read_csv(result.output_dir / "bill_details.csv")
            ocr_df = pd.read_csv(result.output_dir / "ocr_texts.csv")
            run_log = (result.output_dir / "run_log.txt").read_text(encoding="utf-8")

            self.assertEqual(result.success_records, 6)
            self.assertEqual(result.failed_records, 0)
            self.assertEqual(
                list(details_df["invoice_number"]),
                [
                    "BGFP20240615001",
                    "CYFP20240616002",
                    "JTFP20240617003",
                    "CLFP20240618004",
                    "BGFP20240619005",
                    "JTFP20240620006",
                ],
            )
            self.assertEqual(
                list(details_df["bill_date"]),
                [
                    "2024-06-15",
                    "2024-06-16",
                    "2024-06-17",
                    "2024-06-18",
                    "2024-06-19",
                    "2024-06-20",
                ],
            )
            self.assertEqual(
                list(details_df["amount"]),
                [-892.30, -428.50, -156.80, -1280.00, -235.60, -68.00],
            )
            self.assertEqual(list(ocr_df["column_name"]), ["left_column", "right_column"])
            self.assertTrue((ocr_df["layout_mode"] == "two_column").all())
            self.assertIn("layout_mode=two_column", run_log)
            self.assertIn("column_count=2", run_log)
            self.assertEqual(details_df.loc[2, "remark"], "北京到上海出差")
            self.assertEqual(details_df.loc[4, "remark"], "笔记本、签字笔、文件夹")


if __name__ == "__main__":
    unittest.main()
