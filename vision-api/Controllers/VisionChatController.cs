using System.Buffers;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using Azure.Core;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Options;
using vision_api.Models;
using vision_api.Services;

namespace vision_api.Controllers;

[ApiController]
[Route("api/vision")]
public sealed class VisionChatController : ControllerBase
{
    private readonly SessionStore _sessionStore;
    private readonly IOptions<AzureAiOptions> _optionsAccessor;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly TokenCredential _credential;

    public VisionChatController(
        SessionStore sessionStore,
        IOptions<AzureAiOptions> optionsAccessor,
        IHttpClientFactory httpClientFactory,
        TokenCredential credential)
    {
        _sessionStore = sessionStore;
        _optionsAccessor = optionsAccessor;
        _httpClientFactory = httpClientFactory;
        _credential = credential;
    }

    [HttpPost("chat/stream")]
    [Consumes("multipart/form-data")]
    public async Task<IActionResult> StreamChat([FromForm] IFormFile? file, [FromForm] string message, [FromForm] string? sessionId, CancellationToken cancellationToken)
    {
        var options = _optionsAccessor.Value;
        if (string.IsNullOrWhiteSpace(message)) return BadRequest(new { error = "Message is required." });

        var sid = string.IsNullOrWhiteSpace(sessionId) ? Guid.NewGuid().ToString("N") : sessionId!;
        _sessionStore.EnsureSessionDir(sid);
        Response.Headers["x-session-id"] = sid;

        string? imageUrl = null;
        if (file is not null && file.Length > 0)
        {
            var imageExt = Path.GetExtension(file.FileName);
            var imageName = Guid.NewGuid().ToString("N") + imageExt;
            var imagePath = _sessionStore.BuildSessionImagePath(sid, imageName);
            await using (var fs = System.IO.File.Create(imagePath))
            {
                await file.CopyToAsync(fs, cancellationToken);
            }
            imageUrl = _sessionStore.BuildSessionImageUrl(sid, imageName);
        }

        var history = await _sessionStore.LoadHistoryAsync(sid);
        history.Add(new ChatTurn("user", message, imageUrl));
        await _sessionStore.SaveHistoryAsync(sid, history);

        var chatMessages = history.Select(h => new
        {
            role = h.Role,
            content = _sessionStore.BuildContentForTurn(sid, h)
        }).ToArray();

        var chatEndpoint = ResolveChatEndpoint(options);
        if (string.IsNullOrWhiteSpace(chatEndpoint))
        {
            return Problem("AzureAI:ResponsesEndpoint is missing in configuration.", statusCode: 500);
        }

        var payload = new Dictionary<string, object>
        {
            ["model"] = string.IsNullOrWhiteSpace(options.ChatModel) ? options.Model : options.ChatModel,
            ["messages"] = chatMessages,
            ["temperature"] = 0.2,
            ["stream"] = true
        };

        var token = await _credential.GetTokenAsync(new TokenRequestContext(new[] { options.Scope ?? "https://cognitiveservices.azure.com/.default" }), cancellationToken);

        var client = _httpClientFactory.CreateClient("foundry");
        using var request = new HttpRequestMessage(HttpMethod.Post, chatEndpoint);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token.Token);
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("text/event-stream"));
        request.Content = JsonContent.Create(payload);

        HttpResponseMessage response;
        try
        {
            response = await client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            var host = new Uri(chatEndpoint).Host;
            string resolved;
            try { resolved = string.Join(',', Dns.GetHostAddresses(host).Select(a => a.ToString())); }
            catch { resolved = "(resolution failed)"; }
            return Problem(title: "Foundry network error", detail: ex.Message + ". Resolved: " + resolved, statusCode: 503);
        }

        if (!response.IsSuccessStatusCode)
        {
            var text = await response.Content.ReadAsStringAsync(cancellationToken);
            return Problem(title: "Vision chat request failed", detail: text, statusCode: (int)response.StatusCode);
        }

        Response.StatusCode = 200;
        Response.ContentType = "text/event-stream";

        var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        var buffer = ArrayPool<byte>.Shared.Rent(8192);
        var sb = new StringBuilder();

        try
        {
            int bytesRead;
            while ((bytesRead = await stream.ReadAsync(buffer.AsMemory(0, buffer.Length), cancellationToken)) > 0)
            {
                var chunk = Encoding.UTF8.GetString(buffer, 0, bytesRead);
                var dataBytes = Encoding.UTF8.GetBytes(chunk);
                await Response.Body.WriteAsync(dataBytes, 0, dataBytes.Length, cancellationToken);
                await Response.Body.FlushAsync(cancellationToken);
                sb.Append(chunk);
            }
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(buffer);
        }

        var assistantText = ResponseParsing.ExtractChatCompletionText(sb.ToString());
        if (string.IsNullOrWhiteSpace(assistantText)) assistantText = sb.ToString();

        history = await _sessionStore.LoadHistoryAsync(sid);
        history.Add(new ChatTurn("assistant", assistantText, null));
        await _sessionStore.SaveHistoryAsync(sid, history);

        return new EmptyResult();
    }

    [HttpPost("chat")]
    [Consumes("multipart/form-data")]
    public async Task<IActionResult> Chat([FromForm] IFormFile? file, [FromForm] string message, [FromForm] string? sessionId, CancellationToken cancellationToken)
    {
        var options = _optionsAccessor.Value;
        if (string.IsNullOrWhiteSpace(message)) return BadRequest(new { error = "Message is required." });

        var sid = string.IsNullOrWhiteSpace(sessionId) ? Guid.NewGuid().ToString("N") : sessionId!;
        _sessionStore.EnsureSessionDir(sid);

        string? imageUrl = null;
        if (file is not null && file.Length > 0)
        {
            var imageExt = Path.GetExtension(file.FileName);
            var imageName = Guid.NewGuid().ToString("N") + imageExt;
            var imagePath = _sessionStore.BuildSessionImagePath(sid, imageName);
            await using (var fs = System.IO.File.Create(imagePath))
            {
                await file.CopyToAsync(fs, cancellationToken);
            }
            imageUrl = _sessionStore.BuildSessionImageUrl(sid, imageName);
        }

        var history = await _sessionStore.LoadHistoryAsync(sid);
        history.Add(new ChatTurn("user", message, imageUrl));
        await _sessionStore.SaveHistoryAsync(sid, history);

        var chatMessages = history.Select(h => new
        {
            role = h.Role,
            content = _sessionStore.BuildContentForTurn(sid, h)
        }).ToArray();

        var chatEndpoint = ResolveChatEndpoint(options);
        if (string.IsNullOrWhiteSpace(chatEndpoint))
        {
            return Problem("AzureAI:ResponsesEndpoint is missing in configuration.", statusCode: 500);
        }

        var payload = new
        {
            model = string.IsNullOrWhiteSpace(options.ChatModel) ? options.Model : options.ChatModel,
            messages = chatMessages
        };

        var token = await _credential.GetTokenAsync(new TokenRequestContext(new[] { options.Scope ?? "https://cognitiveservices.azure.com/.default" }), cancellationToken);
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
            return Problem(title: "Foundry network error", detail: ex.Message + ". Resolved: " + resolved, statusCode: 503);
        }

        var responseText = await response.Content.ReadAsStringAsync(cancellationToken);
        if (!response.IsSuccessStatusCode)
        {
            return Problem(title: "Vision chat request failed", detail: responseText, statusCode: (int)response.StatusCode);
        }

        var assistantText = ResponseParsing.ExtractChatCompletionText(responseText);
        history.Add(new ChatTurn("assistant", assistantText, null));
        await _sessionStore.SaveHistoryAsync(sid, history);

        return Ok(new VisionChatResponse(
            reply: assistantText,
            model: string.IsNullOrWhiteSpace(options.ChatModel) ? options.Model : options.ChatModel,
            createdAtUtc: DateTime.UtcNow,
            sessionId: sid));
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
}
