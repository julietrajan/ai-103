# Azure Computer Vision Streamlit demo

A standalone Python demo; the existing React UI and .NET API are unchanged.

## Features

Choose one feature at a time in the sidebar:

- **Image captions**: a sentence and confidence score.
- **Dense captions**: region captions with numbered bounding boxes.
- **Image tags**: tags with a confidence filter.
- **Object detection**: labeled bounding boxes with a confidence filter.
- **OCR / read text**: line polygons, extracted text, word confidences, and text download.
- **Smart crop**: square, portrait, or landscape crops with PNG download.

Each feature also includes the raw Azure JSON and a JSON download. Changing a
confidence filter or downloading results does not make another API call.
Changing the image, feature, endpoint, or crop ratio requires clicking Analyze again.
There are no mock responses.

## Keyless Entra ID setup

Prerequisites: Python 3.10+, Azure CLI, and an Azure Computer Vision resource.
The endpoint defaults to the resource in the supplied screenshot:
`https://dec18cv.cognitiveservices.azure.com/`.
Override it in the sidebar or with `VISION_ENDPOINT`.

1. In Azure Portal, open the Vision resource, then **Access control (IAM)**.
   Have an authorized administrator assign **Cognitive Services User** to your
   signed-in identity at the resource scope. Subscription Contributor alone does
   not grant Vision data-plane access. Allow several minutes for role propagation.
2. Sign in and select the subscription containing the resource:

   ```powershell
   az login
   az account set --subscription "<your-subscription-id>"
   ```

3. Install and start from this folder:

   ```powershell
   Set-Location "C:\Users\julietrajan\githubdemos\ai-103 vision\streamlit-app"
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   $env:VISION_ENDPOINT = "https://dec18cv.cognitiveservices.azure.com/"
   .\.venv\Scripts\python.exe -m streamlit run app.py
   ```

Open <http://localhost:8501>. Upload an image, choose a feature, and click
**Analyze image**. Azure calls may incur normal resource charges.

If a traceback reports a string/integer comparison for `width="stretch"`, an
older Streamlit installation is running. The app uses `use_container_width=True`
for compatibility. Use the explicit virtual-environment command above to run
with the dependencies installed for this demo.

`DefaultAzureCredential` acquires Entra tokens; no API key or client secret is
required. Locally it can use your Azure CLI login. If other credentials are
configured in your environment, the default credential chain may use those
first. When hosted on Azure, enable a managed identity and assign that identity
the same resource role.

As requested for this local demo, this is **Azure service authentication**, not a
visitor sign-in screen. It runs on loopback by default. Do not expose it publicly
without separate app authentication and authorization.

## Demo tips and limits

- Captions and dense captions require a supported GPU region; **East US** is supported.
- Use a busy photo for dense captions, everyday objects for detection, and a
  sharp sign or handwritten note for OCR. Smart crop is easiest to demonstrate
  with an off-center subject.
- Supports single-frame JPEG, PNG, WebP, BMP, and TIFF uploads. OCR here accepts
  images, not PDFs; document processing is a separate Azure Document Intelligence scenario.
- Images must be smaller than 20 MB, with each dimension 51-15,999 pixels.
  The demo additionally limits images to 25 megapixels to bound local memory use.
- Preview pixels are EXIF-oriented and converted to PNG before analysis so
  overlays match the input. The converted PNG must also be smaller than 20 MB.
- Uploads and results stay in the current Streamlit session, not a shared
  application cache or local image files. Only clicking Analyze sends the
  normalized image to Azure. Use non-sensitive demo images.
- HTTP 403 usually means missing data-plane RBAC or blocked resource networking;
  HTTP 401 usually means credentials, tenant, or endpoint configuration;
  HTTP 429 means throttling. Errors are displayed, never replaced with fake output.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests use synthetic images and mocked Azure responses; no credentials or billable
API calls are needed.

## Service lifecycle

Azure Vision Image Analysis 3.2 and 4.0 are deprecated and will shut down on
**September 25, 2028**. This demo intentionally uses Image Analysis 4.0 to
demonstrate the existing Computer Vision resource, not as a recommendation for
a new long-lived production system.

- [Python SDK and Entra prerequisites](https://learn.microsoft.com/python/api/overview/azure/ai-vision-imageanalysis-readme?view=azure-python)
- [Image Analysis overview and retirement notice](https://learn.microsoft.com/azure/ai-services/computer-vision/overview-image-analysis)
