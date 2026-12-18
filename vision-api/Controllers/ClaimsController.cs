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
[Route("api/claims")]
public sealed class ClaimsController : ControllerBase
{
    private readonly SessionStore _sessionStore;
    private readonly ContentUnderstandingService _contentUnderstandingService;
    private readonly IOptions<AzureAiOptions> _optionsAccessor;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly TokenCredential _credential;

    public ClaimsController(
        SessionStore sessionStore,
        ContentUnderstandingService contentUnderstandingService,
        IOptions<AzureAiOptions> optionsAccessor,
        IHttpClientFactory httpClientFactory,
        TokenCredential credential)
    {
        _sessionStore = sessionStore;
        _contentUnderstandingService = contentUnderstandingService;
        _optionsAccessor = optionsAccessor;
        _httpClientFactory = httpClientFactory;
        _credential = credential;
    }

    [HttpPost("understand")]
    [Consumes("multipart/form-data")]
    public async Task<IActionResult> UnderstandClaim(
        [FromForm] List<IFormFile>? files,
        [FromForm] IFormFile? file,
        [FromForm] string message,
        [FromForm] string? sessionId,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(message))
        {
            return BadRequest(new { error = "Message is required." });
        }

        var options = _optionsAccessor.Value;
        var sid = string.IsNullOrWhiteSpace(sessionId) ? Guid.NewGuid().ToString("N") : sessionId!;
        _sessionStore.EnsureSessionDir(sid);

        string? extractedContent = null;
        string extractionModel = string.IsNullOrWhiteSpace(options.ContentUnderstandingModelId)
            ? "prebuilt-layout"
            : options.ContentUnderstandingModelId;

        var uploadedFiles = new List<IFormFile>();
        if (files is not null && files.Count > 0)
        {
            uploadedFiles.AddRange(files.Where(f => f is not null && f.Length > 0));
        }
        else if (file is not null && file.Length > 0)
        {
            uploadedFiles.Add(file);
        }

        if (uploadedFiles.Count > 0)
        {
            var extractedSections = new List<string>();

            foreach (var uploadedFile in uploadedFiles)
            {
                var imageExt = Path.GetExtension(uploadedFile.FileName);
                var imageName = Guid.NewGuid().ToString("N") + imageExt;
                var imagePath = _sessionStore.BuildSessionImagePath(sid, imageName);

                await using (var fs = System.IO.File.Create(imagePath))
                {
                    await uploadedFile.CopyToAsync(fs, cancellationToken);
                }

                var bytes = await System.IO.File.ReadAllBytesAsync(imagePath, cancellationToken);
                var analyze = await _contentUnderstandingService.AnalyzeAsync(bytes, uploadedFile.ContentType, cancellationToken);
                if (!analyze.Success)
                {
                    var detail = $"{uploadedFile.FileName}: {analyze.Error}";
                    return Problem(title: "Content Understanding failed", detail: detail, statusCode: 502);
                }

                extractionModel = analyze.Model ?? extractionModel;
                var content = analyze.Content ?? string.Empty;
                extractedSections.Add($"# Artifact: {uploadedFile.FileName}\n\n{content}");
            }

            extractedContent = string.Join("\n\n---\n\n", extractedSections);

            await _sessionStore.SaveClaimContextAsync(
                sid,
                new ClaimExtractionContext(extractedContent ?? string.Empty, extractionModel, DateTime.UtcNow));
        }
        else
        {
            var context = await _sessionStore.LoadClaimContextAsync(sid);
            if (context is null || string.IsNullOrWhiteSpace(context.ExtractedContent))
            {
                return BadRequest(new { error = "Please upload a claim artifact first so Content Understanding can extract structured content." });
            }

            extractedContent = context.ExtractedContent;
            extractionModel = context.ContentUnderstandingModel;
        }

        var answer = await GenerateClaimAnswerAsync(message, extractedContent ?? string.Empty, options, cancellationToken);
        if (!answer.Success)
        {
            return Problem(title: "Claim answer generation failed", detail: answer.Error, statusCode: answer.StatusCode);
        }

        var history = await _sessionStore.LoadHistoryAsync(sid);
        history.Add(new ChatTurn("user", message, null));
        history.Add(new ChatTurn("assistant", answer.Markdown ?? string.Empty, null));
        await _sessionStore.SaveHistoryAsync(sid, history);

        var preview = BuildPreview(extractedContent ?? string.Empty, 800);

        return Ok(new ClaimUnderstandingResponse(
            SessionId: sid,
            AnswerMarkdown: answer.Markdown ?? string.Empty,
            ExtractedContentPreview: preview,
            ContentUnderstandingModel: extractionModel,
            CreatedAtUtc: DateTime.UtcNow));
    }

    private async Task<(bool Success, int StatusCode, string? Markdown, string? Error)> GenerateClaimAnswerAsync(
        string userQuestion,
        string extractedContent,
        AzureAiOptions options,
        CancellationToken cancellationToken)
    {
        var chatEndpoint = ResolveChatEndpoint(options);
        if (string.IsNullOrWhiteSpace(chatEndpoint))
        {
            return (false, 500, null, "AzureAI:ResponsesEndpoint/ChatCompletionsEndpoint is not configured.");
        }

        var groundingPrompt = $"""
You are an insurance claim assistant.
Use ONLY the extracted document content below.
If data is missing, explicitly say what is missing.

Extracted content:
---
{extractedContent}
---

User question: {userQuestion}

Return concise markdown with sections:
- Answer
- Evidence from extracted content
- Missing information for adjuster review
""";

        var payload = new
        {
            model = string.IsNullOrWhiteSpace(options.ChatModel) ? options.Model : options.ChatModel,
            messages = new object[]
            {
                new { role = "system", content = "You summarize insurance claim information from extracted document text." },
                new { role = "user", content = groundingPrompt }
            },
            temperature = 0.1
        };

        var token = await _credential.GetTokenAsync(
            new TokenRequestContext(new[] { options.Scope ?? "https://cognitiveservices.azure.com/.default" }),
            cancellationToken);

        var client = _httpClientFactory.CreateClient("foundry");
        using var request = new HttpRequestMessage(HttpMethod.Post, chatEndpoint);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token.Token);
        request.Content = JsonContent.Create(payload);

        HttpResponseMessage response;
        try
        {
            response = await client.SendAsync(request, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            var host = new Uri(chatEndpoint).Host;
            string resolved;
            try { resolved = string.Join(',', Dns.GetHostAddresses(host).Select(a => a.ToString())); }
            catch { resolved = "(resolution failed)"; }
            return (false, 503, null, "Foundry network error: " + ex.Message + ". Resolved: " + resolved);
        }

        var responseText = await response.Content.ReadAsStringAsync(cancellationToken);
        if (!response.IsSuccessStatusCode)
        {
            return (false, (int)response.StatusCode, null, responseText);
        }

        var markdown = ResponseParsing.ExtractChatCompletionText(responseText);
        if (string.IsNullOrWhiteSpace(markdown))
        {
            markdown = "No answer text returned by model.";
        }

        return (true, 200, markdown, null);
    }

    private static string ResolveChatEndpoint(AzureAiOptions options)
    {
        if (!string.IsNullOrWhiteSpace(options.ChatCompletionsEndpoint))
        {
            return options.ChatCompletionsEndpoint;
        }

        if (string.IsNullOrWhiteSpace(options.ResponsesEndpoint))
        {
            return string.Empty;
        }

        return options.ResponsesEndpoint.Replace("/responses", "/chat/completions", StringComparison.OrdinalIgnoreCase);
    }

    private static string BuildPreview(string content, int maxLength)
    {
        if (string.IsNullOrWhiteSpace(content)) return string.Empty;
        return content.Length <= maxLength ? content : content[..maxLength] + "...";
    }
}
