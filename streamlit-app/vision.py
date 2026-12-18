from io import BytesIO
from urllib.parse import urlsplit

from azure.ai.vision.imageanalysis import ImageAnalysisClient
from azure.ai.vision.imageanalysis.models import ImageAnalysisResult, VisualFeatures
from azure.identity import DefaultAzureCredential
from PIL import Image, ImageOps


DEFAULT_ENDPOINT = "https://dec18cv.cognitiveservices.azure.com/"
MAX_IMAGE_BYTES = 20_000_000
MAX_IMAGE_PIXELS = 25_000_000

FEATURES = {
    "Image captions": VisualFeatures.CAPTION,
    "Dense captions": VisualFeatures.DENSE_CAPTIONS,
    "Image tags": VisualFeatures.TAGS,
    "Object detection": VisualFeatures.OBJECTS,
    "OCR / read text": VisualFeatures.READ,
    "Smart crop": VisualFeatures.SMART_CROPS,
}


def validate_endpoint(endpoint: str) -> str:
    endpoint = endpoint.strip()
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(".cognitiveservices.azure.com")
        or parsed.netloc != parsed.hostname
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Use an Azure resource endpoint such as "
            "https://your-resource.cognitiveservices.azure.com/ "
            "(HTTPS, no path, query, credentials, or port)."
        )
    return endpoint.rstrip("/")


def prepare_image(data: bytes) -> tuple[Image.Image, bytes]:
    if not data or len(data) >= MAX_IMAGE_BYTES:
        raise ValueError("Choose a nonempty image smaller than 20 MB.")
    with Image.open(BytesIO(data)) as source:
        width, height = source.size
        if not (50 < width < 16_000 and 50 < height < 16_000):
            raise ValueError("Image width and height must each be 51-15,999 pixels.")
        if width * height > MAX_IMAGE_PIXELS:
            raise ValueError("For this local demo, choose an image of at most 25 megapixels.")
        if getattr(source, "n_frames", 1) != 1:
            raise ValueError("Choose a single-frame image, not an animation or multipage file.")
        # Send exactly the oriented pixels shown in the preview so boxes line up.
        image = ImageOps.exif_transpose(source).convert("RGB")
    output = BytesIO()
    image.save(output, format="PNG")
    image_data = output.getvalue()
    if len(image_data) >= MAX_IMAGE_BYTES:
        raise ValueError("The decoded image exceeds 20 MB as PNG. Choose a smaller image.")
    return image, image_data


def analyze_image(
    endpoint: str,
    image_data: bytes,
    feature: str,
    crop_ratio: float = 1.0,
) -> ImageAnalysisResult:
    endpoint = validate_endpoint(endpoint)
    if feature not in FEATURES:
        raise ValueError("Choose one of the supported demo features.")
    if not 0.75 <= crop_ratio <= 1.8:
        raise ValueError("Smart crop aspect ratio must be between 0.75 and 1.80.")
    with DefaultAzureCredential() as credential:
        with ImageAnalysisClient(
            endpoint=endpoint,
            credential=credential,
            connection_timeout=10,
            read_timeout=60,
            retry_total=2,
        ) as client:
            return client.analyze(
                image_data=image_data,
                visual_features=[FEATURES[feature]],
                smart_crops_aspect_ratios=(
                    [crop_ratio] if feature == "Smart crop" else None
                ),
                gender_neutral_caption=True,
                language="en",
            )
