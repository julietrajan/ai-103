import hashlib
import json
import os
from io import BytesIO

import streamlit as st
from azure.ai.vision.imageanalysis.models import ImageAnalysisResult, ImageBoundingBox
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.identity import CredentialUnavailableError
from PIL import Image, ImageDraw, UnidentifiedImageError

from vision import DEFAULT_ENDPOINT, FEATURES, analyze_image, prepare_image, validate_endpoint


DESCRIPTIONS = {
    "Image captions": (
        "Describe the whole image in one sentence, with a confidence score.",
        "Try a street scene, a landscape, or a photo of an activity.",
    ),
    "Dense captions": (
        "Describe individual regions and see where each caption belongs.",
        "Try a busy scene with several objects or activities.",
    ),
    "Image tags": (
        "Discover objects, scenery, and activities as searchable image tags.",
        "Try a photo with a clear subject and an interesting background.",
    ),
    "Object detection": (
        "Locate recognized physical objects with labeled bounding boxes.",
        "Try a photo of vehicles, furniture, animals, or everyday objects.",
    ),
    "OCR / read text": (
        "Extract printed or handwritten text and highlight each detected line.",
        "Try a sign, a menu, or a clear photo of handwritten notes. Images only, not PDFs.",
    ),
    "Smart crop": (
        "Find an important region and crop it for a thumbnail.",
        "Try an off-center subject, then compare square, portrait, and landscape crops.",
    ),
}


def draw_box(draw: ImageDraw.ImageDraw, box: ImageBoundingBox, label: str) -> None:
    x, y = box.x, box.y
    draw.rectangle((x, y, x + box.width, y + box.height), outline="#0078D4", width=4)
    draw.text((x + 4, y + 4), label, fill="white", stroke_width=2, stroke_fill="#172B4D")


def render_result(
    result: ImageAnalysisResult, image: Image.Image, feature: str, threshold: float
) -> None:
    st.subheader("Analysis results")
    if feature == "Image captions":
        if result.caption is None:
            st.info("Azure returned no caption for this image.")
        else:
            st.success(result.caption.text)
            st.metric("Caption confidence", f"{result.caption.confidence:.1%}")

    elif feature in ("Dense captions", "Object detection"):
        overlay = image.copy()
        draw = ImageDraw.Draw(overlay)
        rows = []
        if feature == "Dense captions" and result.dense_captions is not None:
            for item in result.dense_captions.list:
                if item.confidence >= threshold:
                    number = len(rows) + 1
                    draw_box(draw, item.bounding_box, str(number))
                    rows.append({
                        "Region": number, "Caption": item.text,
                        "Confidence": f"{item.confidence:.1%}",
                    })
        elif feature == "Object detection" and result.objects is not None:
            for item in result.objects.list:
                if not item.tags:
                    continue
                tag = max(item.tags, key=lambda value: value.confidence)
                if tag.confidence >= threshold:
                    number = len(rows) + 1
                    draw_box(draw, item.bounding_box, f"{number}: {tag.name}")
                    rows.append({
                        "Object": number, "Label": tag.name,
                        "Confidence": f"{tag.confidence:.1%}",
                    })
        if rows:
            st.image(overlay, caption="Numbered regions returned by Azure", use_container_width=True)
            st.dataframe(rows, hide_index=True, use_container_width=True)
        else:
            st.info("No regions found at this confidence threshold. Try lowering the filter.")

    elif feature == "Image tags":
        tags = [] if result.tags is None else [
            {"Tag": tag.name, "Confidence": f"{tag.confidence:.1%}"}
            for tag in sorted(result.tags.list, key=lambda item: item.confidence, reverse=True)
            if tag.confidence >= threshold
        ]
        if tags:
            st.dataframe(tags, hide_index=True, use_container_width=True)
        else:
            st.info("No tags found at this confidence threshold.")

    elif feature == "OCR / read text":
        lines = [] if result.read is None else [
            line for block in result.read.blocks for line in block.lines
        ]
        if lines:
            overlay = image.copy()
            draw = ImageDraw.Draw(overlay)
            for number, line in enumerate(lines, start=1):
                points = [(point.x, point.y) for point in line.bounding_polygon]
                if points:
                    draw.line(points + [points[0]], fill="#0078D4", width=3)
                    draw.text(points[0], str(number), fill="#0078D4")
            text = "\n".join(line.text for line in lines)
            st.image(overlay, caption="Detected text lines", use_container_width=True)
            st.text_area("Extracted text", text, height=220)
            st.download_button("Download text", text, "vision-text.txt", "text/plain")
            with st.expander("Word confidence scores"):
                st.dataframe([
                    {"Line": number, "Word": word.text, "Confidence": f"{word.confidence:.1%}"}
                    for number, line in enumerate(lines, start=1) for word in line.words
                ], hide_index=True, use_container_width=True)
        else:
            st.info("Azure found no readable text. Try a sharper or better-lit image.")

    elif feature == "Smart crop":
        crops = [] if result.smart_crops is None else result.smart_crops.list
        for number, crop in enumerate(crops, start=1):
            box = crop.bounding_box
            cropped = image.crop((box.x, box.y, box.x + box.width, box.y + box.height))
            st.image(cropped, caption=f"Azure smart crop ({crop.aspect_ratio:.2f} width / height)")
            output = BytesIO()
            cropped.save(output, format="PNG")
            st.download_button(
                "Download cropped image", output.getvalue(), f"smart-crop-{number}.png",
                "image/png", key=f"crop-{number}",
            )
        if not crops:
            st.info("Azure returned no smart crops for this image.")

    raw_json = json.dumps(result.as_dict(), indent=2, ensure_ascii=False)
    with st.expander("Raw Azure response"):
        st.json(raw_json)
    st.download_button("Download JSON", raw_json, "vision-result.json", "application/json")


def main() -> None:
    st.set_page_config(page_title="Azure Vision Demo", page_icon=":camera:", layout="wide")
    st.title("Azure Computer Vision")
    st.caption("An interactive Image Analysis playground | Microsoft Entra ID | No API keys")

    with st.sidebar:
        st.header("Demo controls")
        endpoint = st.text_input(
            "Azure Vision endpoint", value=os.getenv("VISION_ENDPOINT", DEFAULT_ENDPOINT)
        )
        feature = st.radio("Choose a functionality", list(FEATURES))
        crop_ratio = 1.0
        if feature == "Smart crop":
            crop_ratio = st.selectbox(
                "Crop aspect ratio (width / height)",
                [1.0, 0.75, 4 / 3, 16 / 9],
                format_func=lambda value: {
                    1.0: "Square (1:1)", 0.75: "Portrait (3:4)",
                    4 / 3: "Landscape (4:3)", 16 / 9: "Widescreen (16:9)",
                }[value],
            )
        threshold = 0.0
        if feature in ("Dense captions", "Image tags", "Object detection"):
            threshold = st.slider("Minimum confidence", 0.0, 1.0, 0.5, 0.05)
            st.caption("Display filter only; changing this does not call Azure again.")
        with st.expander("Entra ID setup"):
            st.code("az login\naz account set --subscription <subscription-id>", language="powershell")
            st.write(
                "Assign your identity the Cognitive Services User role on this Vision resource. "
                "DefaultAzureCredential uses your developer credentials locally, "
                "or a managed identity when hosted."
            )
            st.caption("This authenticates Azure API calls, not visitors to this local demo.")
        st.caption("Image Analysis 4.0 retires September 25, 2028.")

    st.header(feature)
    description, suggestion = DESCRIPTIONS[feature]
    st.write(description)
    st.info(suggestion)
    uploaded = st.file_uploader("Upload an image", type=["jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"])
    st.caption(
        "Your image is sent to your configured Azure Vision resource only when you click Analyze. "
        "Use non-sensitive demo images. Max 20 MB / 25 megapixels."
    )
    if uploaded is None:
        st.info("Upload an image, choose a functionality, then select Analyze image.")
        return

    try:
        image, image_data = prepare_image(uploaded.getvalue())
        normalized_endpoint = validate_endpoint(endpoint)
    except (ValueError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        st.error(f"Cannot prepare this request: {error}")
        return

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Input image")
        st.image(image, use_container_width=True)
        st.caption(f"{image.width:,} x {image.height:,} pixels")

    # Bind results to the exact request, not the display-only confidence slider.
    request_key = (hashlib.sha256(image_data).hexdigest(), normalized_endpoint, feature, crop_ratio)
    saved = st.session_state.get("analysis")
    if saved is not None and saved["request_key"] != request_key:
        del st.session_state["analysis"]
    with right:
        if st.button("Analyze image", type="primary", use_container_width=True):
            st.session_state.pop("analysis", None)
            try:
                with st.spinner(f"Running {feature.lower()} with Azure Vision..."):
                    result = analyze_image(normalized_endpoint, image_data, feature, crop_ratio)
                st.session_state["analysis"] = {"request_key": request_key, "result": result}
            except (CredentialUnavailableError, ClientAuthenticationError):
                st.error(
                    "Entra authentication failed. Run az login, select the correct subscription, "
                    "and check your DefaultAzureCredential configuration."
                )
            except HttpResponseError as error:
                hints = {
                    401: "Run az login again and check the resource endpoint and tenant.",
                    403: "Assign Cognitive Services User on this resource; allow time for RBAC propagation. "
                         "Also check the resource firewall/private endpoint settings.",
                    429: "Azure is throttling requests. Wait and try again.",
                }
                detail = error.error.message if error.error is not None else error.message
                st.error(f"Azure Vision request failed (HTTP {error.status_code}): {detail}")
                if error.status_code in hints:
                    st.info(hints[error.status_code])
                if feature in ("Image captions", "Dense captions"):
                    st.info("Captions require a supported region, such as East US.")
            except (ServiceRequestError, ServiceResponseError) as error:
                st.error(f"Cannot reach Azure Vision. Check the endpoint and network connection: {error}")
        saved = st.session_state.get("analysis")
        if saved is not None and saved["request_key"] == request_key:
            render_result(saved["result"], image, feature, threshold)


if __name__ == "__main__":
    main()
