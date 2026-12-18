import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from azure.ai.vision.imageanalysis.models import ImageAnalysisResult
from azure.core.exceptions import ClientAuthenticationError, HttpResponseError
from PIL import Image, UnidentifiedImageError
from streamlit.testing.v1 import AppTest

import vision


APP = Path(__file__).resolve().parents[1] / "app.py"
BOX = {"x": 10, "y": 10, "w": 80, "h": 60}
POLYGON = [{"x": 5, "y": 5}, {"x": 80, "y": 5}, {"x": 80, "y": 30}, {"x": 5, "y": 30}]


def image_bytes(size: tuple[int, int] = (200, 150), orientation: int = 1) -> bytes:
    output = BytesIO()
    image = Image.new("RGB", size, "white")
    exif = Image.Exif()
    exif[274] = orientation
    image.save(output, format="JPEG", exif=exif)
    return output.getvalue()


def analysis_result() -> ImageAnalysisResult:
    return ImageAnalysisResult({
        "modelVersion": "2023-10-01",
        "metadata": {"width": 200, "height": 150},
        "captionResult": {"text": "A demo image", "confidence": 0.95},
        "denseCaptionsResult": {"values": [
            {"text": "A white rectangle", "confidence": 0.9, "boundingBox": BOX},
        ]},
        "tagsResult": {"values": [
            {"name": "rectangle", "confidence": 0.9},
            {"name": "shape", "confidence": 0.3},
        ]},
        "objectsResult": {"values": [
            {"boundingBox": BOX, "tags": [{"name": "rectangle", "confidence": 0.9}]},
        ]},
        "readResult": {"blocks": [
            {"lines": [{
                "text": text, "boundingPolygon": POLYGON,
                "words": [{"text": text, "boundingPolygon": POLYGON, "confidence": 0.99}],
            }]} for text in ("FIRST BLOCK", "SECOND BLOCK")
        ]},
        "smartCropsResult": {"values": [{"aspectRatio": 1.0, "boundingBox": BOX}]},
    })


class ImageValidationTests(unittest.TestCase):
    def test_preview_and_submitted_pixels_have_same_exif_orientation(self):
        image, data = vision.prepare_image(image_bytes(orientation=6))
        submitted = Image.open(BytesIO(data))
        self.assertEqual(image.size, (150, 200))
        self.assertEqual(submitted.size, image.size)
        self.assertEqual(submitted.tobytes(), image.tobytes())

    def test_rejects_bad_size_dimensions_and_format(self):
        for data in (b"", b"x" * vision.MAX_IMAGE_BYTES, image_bytes((50, 100))):
            with self.subTest(length=len(data)):
                with self.assertRaises(ValueError):
                    vision.prepare_image(data)
        with self.assertRaises(UnidentifiedImageError):
            vision.prepare_image(b"not an image")

    def test_rejects_animations(self):
        output = BytesIO()
        Image.new("RGB", (100, 100), "red").save(
            output, format="PNG", save_all=True,
            append_images=[Image.new("RGB", (100, 100), "blue")],
        )
        with self.assertRaisesRegex(ValueError, "single-frame"):
            vision.prepare_image(output.getvalue())

    def test_endpoint_rejects_token_leak_destinations(self):
        for endpoint in (
            "http://demo.cognitiveservices.azure.com",
            "https://example.com",
            "https://demo.cognitiveservices.azure.com.example.com",
            "https://user@demo.cognitiveservices.azure.com",
            "https://demo.cognitiveservices.azure.com:443",
            "https://demo.cognitiveservices.azure.com/path",
            "https://demo.cognitiveservices.azure.com?query=1",
        ):
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(ValueError):
                    vision.validate_endpoint(endpoint)


class AzureRequestTests(unittest.TestCase):
    def test_each_feature_uses_entra_and_only_requests_selected_feature(self):
        with patch("vision.DefaultAzureCredential") as credential, patch(
            "vision.ImageAnalysisClient"
        ) as constructor:
            client = constructor.return_value.__enter__.return_value
            for name, feature in vision.FEATURES.items():
                with self.subTest(feature=name):
                    vision.analyze_image(vision.DEFAULT_ENDPOINT, b"image", name, 0.75)
                    self.assertIs(
                        constructor.call_args.kwargs["credential"],
                        credential.return_value.__enter__.return_value,
                    )
                    self.assertEqual(client.analyze.call_args.kwargs["visual_features"], [feature])
                    self.assertEqual(
                        client.analyze.call_args.kwargs["smart_crops_aspect_ratios"],
                        [0.75] if name == "Smart crop" else None,
                    )
            credential.return_value.__exit__.assert_called()
            constructor.return_value.__exit__.assert_called()

    def test_service_errors_propagate_instead_of_fake_results(self):
        with patch("vision.DefaultAzureCredential"), patch("vision.ImageAnalysisClient") as factory:
            factory.return_value.__enter__.return_value.analyze.side_effect = HttpResponseError(
                message="Resource denied access"
            )
            with self.assertRaises(HttpResponseError):
                vision.analyze_image(vision.DEFAULT_ENDPOINT, b"image", "Image tags")


class DemoInteractionTests(unittest.TestCase):
    def test_all_features_render_azure_models(self):
        for feature in vision.FEATURES:
            with self.subTest(feature=feature), patch(
                "streamlit.file_uploader", return_value=BytesIO(image_bytes())
            ), patch("vision.analyze_image", return_value=analysis_result()) as analyze:
                app = AppTest.from_file(str(APP), default_timeout=20).run()
                app.radio[0].set_value(feature).run()
                analyze.assert_not_called()
                app.button[0].click().run()
                self.assertFalse(app.exception, [item.message for item in app.exception])
                analyze.assert_called_once()
                self.assertEqual(analyze.call_args.args[2], feature)
                self.assertEqual(len(app.json), 1)
                if feature == "OCR / read text":
                    self.assertEqual(app.text_area[0].value, "FIRST BLOCK\nSECOND BLOCK")
                elif feature == "Smart crop":
                    self.assertTrue(any(
                        item.proto.imgs[0].caption == "Azure smart crop (1.00 width / height)"
                        for item in app.get("image")
                    ))
                elif feature == "Image captions":
                    self.assertEqual(app.success[0].value, "A demo image")
                else:
                    self.assertEqual(len(app.dataframe[0].value), 1)

    def test_confidence_filter_is_local_and_switching_feature_clears_result(self):
        with patch("streamlit.file_uploader", return_value=BytesIO(image_bytes())), patch(
            "vision.analyze_image", return_value=analysis_result()
        ) as analyze:
            app = AppTest.from_file(str(APP), default_timeout=20).run()
            app.radio[0].set_value("Image tags").run()
            app.button[0].click().run()
            self.assertEqual(len(app.dataframe[0].value), 1)
            app.slider[0].set_value(0.0).run()
            self.assertEqual(len(app.dataframe[0].value), 2)
            analyze.assert_called_once()
            app.radio[0].set_value("Object detection").run()
            self.assertNotIn("analysis", app.session_state)
            self.assertEqual(len(app.json), 0)
            self.assertFalse(app.exception)

    def test_failed_retry_does_not_show_previous_success(self):
        with patch("streamlit.file_uploader", return_value=BytesIO(image_bytes())), patch(
            "vision.analyze_image",
            side_effect=[analysis_result(), ClientAuthenticationError(message="Expired")],
        ):
            app = AppTest.from_file(str(APP), default_timeout=20).run()
            app.button[0].click().run()
            self.assertEqual(len(app.success), 1)
            app.button[0].click().run()
            self.assertEqual(len(app.success), 0)
            self.assertIn("Entra authentication failed", app.error[0].value)
            self.assertFalse(app.exception)

    def test_invalid_upload_never_calls_azure(self):
        with patch("streamlit.file_uploader", return_value=BytesIO(b"bad image")), patch(
            "vision.analyze_image"
        ) as analyze:
            app = AppTest.from_file(str(APP), default_timeout=20).run()
            self.assertIn("Cannot prepare this request", app.error[0].value)
            analyze.assert_not_called()
            self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
