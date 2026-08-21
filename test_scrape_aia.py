#!/usr/bin/env python3
import unittest

from scrape_aia import is_product_pdf, normalize_pdf_url, public_product_url, safe_filename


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

    def test_safe_filename(self) -> None:
        self.assertIn("產品", safe_filename("產品 簡介.pdf", "x.pdf"))


if __name__ == "__main__":
    unittest.main()
