#!/usr/bin/env python3
import unittest

from scrape_aia import (
    is_product_pdf,
    normalize_pdf_url,
    overview_value,
    parse_brochure_catalog,
    public_product_url,
    safe_filename,
)


class HelperTests(unittest.TestCase):
    def test_normalize_pdf_url(self) -> None:
        raw = (
            "/content/dam/hk-wise/pdf/products/individuals/zh-hk/"
            "selectwise/vhis-selectwise_tc.pdf.coredownload.inline.pdf"
        )
        self.assertEqual(
            normalize_pdf_url(raw),
            "/content/dam/hk-wise/pdf/products/individuals/zh-hk/selectwise/vhis-selectwise_tc.pdf",
        )

    def test_is_product_pdf(self) -> None:
        self.assertTrue(
            is_product_pdf(
                "https://www.aia.com.hk/content/dam/hk/zh-hk/pdf/product-brochure/individuals/x.pdf"
            )
        )
        self.assertFalse(
            is_product_pdf(
                "https://www.aia.com.hk/content/dam/hk/pdf/form-library/claims/form.pdf"
            )
        )

    def test_public_product_url(self) -> None:
        self.assertEqual(
            public_product_url("/content/hk-wise/zh-hk/products/health/vhis-flexi.html"),
            "https://www.aia.com.hk/zh-hk/products/health/vhis-flexi",
        )

    def test_overview_value(self) -> None:
        self.assertEqual(
            overview_value({"保障期（視乎所選保障）": "最高至100歲"}, "保障期"),
            "最高至100歲",
        )

    def test_safe_filename(self) -> None:
        self.assertIn("產品", safe_filename("產品 簡介.pdf", "x.pdf"))

    def test_parse_brochure_catalog(self) -> None:
        html = """
        <div data-form='[{"question":"危疾保障","answer":"測試計劃","topic":"健康","url":"/content/dam/hk-wise/pdf/products/individuals/zh-hk/demo/demo_tc.pdf"}]'></div>
        """
        rows = parse_brochure_catalog(html, "https://www.aia.com.hk/zh-hk/help-and-support/product-brochures-individuals")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "測試計劃")
        self.assertTrue(rows[0]["pdf_url"].endswith("demo_tc.pdf"))


if __name__ == "__main__":
    unittest.main()
