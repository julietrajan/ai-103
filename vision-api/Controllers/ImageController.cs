using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Azure.Core;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Options;
using vision_api.Models;
using vision_api.Services;

namespace vision_api.Controllers;

[ApiController]
[Route("api")]
public sealed class ImageController : ControllerBase
{
    private readonly IOptions<AzureAiOptions> _optionsAccessor;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly TokenCredential _credential;

    public ImageController(
        IOptions<AzureAiOptions> optionsAccessor,
        IHttpClientFactory httpClientFactory,
        TokenCredential credential)
    {
        _optionsAccessor = optionsAccessor;
        _httpClientFactory = httpClientFactory;
        _credential = credential;
    }

    [HttpPost("image/analyze")]
    [Consumes("multipart/form-data")]
    public async Task<IActionResult> AnalyzeImage([FromForm] IFormFile file, [FromForm] string? prompt, CancellationToken cancellationToken)
    {
        var options = _optionsAccessor.Value;

        if (string.IsNullOrWhiteSpace(options.ResponsesEndpoint))
        {
            return Problem("AzureAI:ResponsesEndpoint is missing in configuration.", statusCode: 500);
        }

        if (string.IsNullOrWhiteSpace(options.Model))
        {
            return Problem("AzureAI:Model is missing in configuration.", statusCode: 500);
        }

        if (file is null || file.Length == 0)
        {
            return BadRequest(new { error = "Please upload an image file." });
        }

        if (!file.ContentType.StartsWith("image/", StringComparison.OrdinalIgnoreCase))
        {
            return BadRequest(new { error = "Only image files are supported." });
        }

        const long maxBytes = 10 * 1024 * 1024;
        if (file.Length > maxBytes)
        {
            return BadRequest(new { error = "Image is too large. Max size is 10 MB." });
        }

        await using var ms = new MemoryStream();
        await file.CopyToAsync(ms, cancellationToken);
        var base64 = Convert.ToBase64String(ms.ToArray());
        var dataUrl = $"data:{file.ContentType};base64,{base64}";

        var userPrompt = string.IsNullOrWhiteSpace(prompt)
            ? "Analyze this image and produce a clear report with sections: Summary, Key Details, Notable Risks, and Suggested Next Steps."
            : prompt;

        var payload = new
        {
            model = options.Model,
            input = new object[]
            {
                new
                {
                    role = "user",
                    content = new object[]
                    {
                        new { type = "input_text", text = userPrompt },
                        new { type = "input_image", image_url = dataUrl }
                    }
                }
            }
        };

        var token = await _credential.GetTokenAsync(
            new TokenRequestContext(new[] { options.Scope ?? "https://cognitiveservices.azure.com/.default" }),
            cancellationToken);

        var client = _httpClientFactory.CreateClient("foundry");
        using var request = new HttpRequestMessage(HttpMethod.Post, options.ResponsesEndpoint);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token.Token);
        request.Content = JsonContent.Create(payload);

        HttpResponseMessage response;
        try
        {
            response = await client.SendAsync(request, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            var host = new Uri(options.ResponsesEndpoint).Host;
            string resolved;
            try { resolved = string.Join(',', Dns.GetHostAddresses(host).Select(a => a.ToString())); }
            catch { resolved = "(resolution failed)"; }
            return Problem(title: "Foundry network error", detail: ex.Message + ". Resolved: " + resolved, statusCode: 503);
        }

        var responseText = await response.Content.ReadAsStringAsync(cancellationToken);
        if (!response.IsSuccessStatusCode)
        {
            return Problem(title: "Foundry request failed", detail: responseText, statusCode: (int)response.StatusCode);
        }

        var markdown = ResponseParsing.ExtractAssistantText(responseText);

        return Ok(new AnalyzeImageResponse(
            markdown: string.IsNullOrWhiteSpace(markdown) ? "No text returned by model." : markdown,
            model: options.Model,
            createdAtUtc: DateTime.UtcNow));
    }

    [HttpPost("images/comic")]
    public async Task<IActionResult> GenerateComic([FromBody] GenerateComicRequest requestBody, CancellationToken cancellationToken)
    {
        var options = _optionsAccessor.Value;

        if (string.IsNullOrWhiteSpace(requestBody.Concept))
        {
            return BadRequest(new { error = "Concept is required." });
        }

        var panelCount = Math.Clamp(requestBody.PanelCount, 1, 12);
        var level = string.IsNullOrWhiteSpace(requestBody.Level) ? "beginner" : requestBody.Level.Trim();

        var imagesEndpoint = ResolveImagesEndpoint(options);
        if (string.IsNullOrWhiteSpace(imagesEndpoint))
        {
            return Problem("AzureAI:ResponsesEndpoint is missing in configuration.", statusCode: 500);
        }

        var instruction = $"""
Create one educational comic-strip image that teaches this concept: {requestBody.Concept}.

Constraints:
- Exactly {panelCount} panels in a single image.
- Audience level: {level}.
- Keep the explanation simple, visual, and memorable.
- Use concise panel captions and clear flow left-to-right.
- Add labels, analogies, and tiny examples suitable for the selected level.
- Style: friendly modern comic illustration, high contrast, readable text.
""";

        var imageResult = await GenerateImageWithPromptAsync(instruction, imagesEndpoint, options, cancellationToken);
        if (!imageResult.Success)
        {
            return Problem(title: "Image generation failed", detail: imageResult.Detail, statusCode: imageResult.StatusCode);
        }

        var model = string.IsNullOrWhiteSpace(options.ImageModel) ? "gpt-image-2" : options.ImageModel;
        return Ok(new GenerateComicResponse(imageResult.ImageDataUrl!, instruction, model, DateTime.UtcNow));
    }

    [HttpPost("images/generic")]
    public async Task<IActionResult> GenerateGeneric([FromBody] GenerateGenericImageRequest requestBody, CancellationToken cancellationToken)
    {
        var options = _optionsAccessor.Value;

        if (string.IsNullOrWhiteSpace(requestBody.Prompt))
        {
            return BadRequest(new { error = "Prompt is required." });
        }

        var audience = string.IsNullOrWhiteSpace(requestBody.Audience) ? "architects" : requestBody.Audience.Trim();
        var style = string.IsNullOrWhiteSpace(requestBody.Style) ? "clean enterprise concept art" : requestBody.Style.Trim();

        var imagesEndpoint = ResolveImagesEndpoint(options);
        if (string.IsNullOrWhiteSpace(imagesEndpoint))
        {
            return Problem("AzureAI:ResponsesEndpoint is missing in configuration.", statusCode: 500);
        }

        var instruction = $"""
Create one modern, professional, non-comic image for this scenario:
{requestBody.Prompt}

Audience:
- {audience}

Requirements:
- Do NOT use comic panels, speech bubbles, cartoon style, or hand-drawn comic effects.
- Style direction: {style}.
- Visualize enterprise architecture with AI agents, real-time analytics, document intelligence, and fraud/risk monitoring signals when relevant.
- Include realistic dashboard widgets, process flows, and data movement cues appropriate for technical architecture conversations.
- Keep typography minimal and legible if any labels are used.
""";

        var imageResult = await GenerateImageWithPromptAsync(instruction, imagesEndpoint, options, cancellationToken);
        if (!imageResult.Success)
        {
            return Problem(title: "Image generation failed", detail: imageResult.Detail, statusCode: imageResult.StatusCode);
        }

        var model = string.IsNullOrWhiteSpace(options.ImageModel) ? "gpt-image-2" : options.ImageModel;
        return Ok(new GenerateGenericImageResponse(imageResult.ImageDataUrl!, instruction, model, DateTime.UtcNow));
    }

    private static string ResolveImagesEndpoint(AzureAiOptions options)
    {
        if (!string.IsNullOrWhiteSpace(options.ImagesEndpoint))
        {
            return options.ImagesEndpoint;
        }

        if (string.IsNullOrWhiteSpace(options.ResponsesEndpoint))
        {
            return string.Empty;
        }

        return options.ResponsesEndpoint.Replace("/responses", "/images/generations", StringComparison.OrdinalIgnoreCase);
    }

    private async Task<ImageGenerationResult> GenerateImageWithPromptAsync(string instruction, string imagesEndpoint, AzureAiOptions options, CancellationToken cancellationToken)
    {
        var payload = new
        {
            model = string.IsNullOrWhiteSpace(options.ImageModel) ? "gpt-image-2" : options.ImageModel,
            prompt = instruction,
            size = "1024x1024"
        };

        var token = await _credential.GetTokenAsync(
            new TokenRequestContext(new[] { options.Scope ?? "https://cognitiveservices.azure.com/.default" }),
            cancellationToken);

        var client = _httpClientFactory.CreateClient("foundry");
        using var request = new HttpRequestMessage(HttpMethod.Post, imagesEndpoint);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token.Token);
        request.Content = JsonContent.Create(payload);

        HttpResponseMessage response;
        try
        {
            response = await client.SendAsync(request, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            var host = new Uri(imagesEndpoint).Host;
            string resolved;
            try { resolved = string.Join(',', Dns.GetHostAddresses(host).Select(a => a.ToString())); }
            catch { resolved = "(resolution failed)"; }
            return new ImageGenerationResult(false, 503, "Foundry network error: " + ex.Message + ". Resolved: " + resolved, null);
        }

        var responseText = await response.Content.ReadAsStringAsync(cancellationToken);
        if (!response.IsSuccessStatusCode)
        {
            return new ImageGenerationResult(false, (int)response.StatusCode, responseText, null);
        }

        var imageDataUrl = ResponseParsing.ExtractGeneratedImageDataUrl(responseText);
        if (string.IsNullOrWhiteSpace(imageDataUrl))
        {
            return new ImageGenerationResult(false, 502, "No image content returned by model.", null);
        }

        return new ImageGenerationResult(true, 200, null, imageDataUrl);
    }

    private sealed record ImageGenerationResult(bool Success, int StatusCode, string? Detail, string? ImageDataUrl);
}
