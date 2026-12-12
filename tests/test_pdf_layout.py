"""Unit tests for the normalized layout-structure JSON output."""

from __future__ import annotations

import unittest


class LayoutStructureTests(unittest.TestCase):
    def test_build_page_layout_normalizes_blocks_ocr_and_regions(self) -> None:
        from hackathon.api.services.layout_engine import build_page_layout

        page = {
            "width": 1240,
            "height": 1754,
            "model_settings": {"use_doc_orientation_classify": False},
            "parsing_res_list": [
                {
                    "block_label": "paragraph_title",
                    "block_content": "  Contract de voluntariat  ",
                    "block_bbox": [10.123, 20.456, 100.789, 40.0],
                    "block_id": 0,
                    "block_order": 2,
                },
                {
                    "block_label": "text",
                    "block_content": "Corpul contractului",
                    "block_bbox": [10, 50, 200, 80],
                    "block_id": 1,
                    "block_order": 1,
                },
            ],
            "overall_ocr_res": {
                "rec_texts": ["Contract de voluntariat", "Corpul contractului", "Fără box"],
                "rec_scores": [0.91, 0.82, 0.5],
                "rec_boxes": [[10.123, 20.456, 100.789, 40.0], [10, 50, 200, 80]],
                "rec_polys": [
                    [[10, 20], [100, 20], [100, 40], [10, 40]],
                    [[10, 50], [200, 50], [200, 80], [10, 80]],
                    [[0, 90], [50, 90], [50, 110], [0, 110]],
                ],
            },
            "layout_det_res": {
                "boxes": [
                    {"label": "text", "score": 0.7, "coordinate": [10, 50, 200, 80]},
                    {"label": "ignored", "score": 0.2, "coordinate": []},
                ]
            },
        }

        layout = build_page_layout(page, page_number=1)

        self.assertEqual(layout["page"], 1)
        self.assertEqual(layout["width"], 1240)
        self.assertEqual(layout["height"], 1754)
        self.assertEqual(
            [block["content"] for block in layout["blocks"]],
            [
                "Corpul contractului",
                "Contract de voluntariat",
            ],
        )
        self.assertEqual(layout["blocks"][1]["bbox"], [10.12, 20.46, 100.79, 40.0])
        self.assertEqual(len(layout["ocrLines"]), 3)
        self.assertEqual(layout["ocrLines"][0]["score"], 0.91)
        self.assertEqual(layout["ocrLines"][2]["bbox"], [0.0, 90.0, 50.0, 110.0])
        self.assertEqual(len(layout["regions"]), 1)
        self.assertEqual(layout["regions"][0]["type"], "text")


if __name__ == "__main__":
    unittest.main()
