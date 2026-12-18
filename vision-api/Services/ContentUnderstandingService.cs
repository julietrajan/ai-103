using System.Net.Http.Headers;
using System.Text;
using System.Text.Json.Nodes;
using Azure.Core;
using Microsoft.Extensions.Options;
using vision_api.Models;

namespace vision_api.Services;

public sealed class ContentUnderstandingService
{
    private readonly IOptions<AzureAiOptions> _optionsAccessor;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly TokenCredential _credential;

    public ContentUnderstandingService(
        IOptions<AzureAiOptions> optionsAccessor,
        IHttpClientFactory httpClientFactory,
        TokenCredential credential)
    {
        _optionsAccessor = optionsAccessor;
        _httpClientFactory = httpClientFactory;
        _credential = credential;
    }

    public async Task<(bool Success, string? Content, string? Model, string? Error)> AnalyzeAsync(
        byte[] fileBytes,
        string contentType,
        CancellationToken cancellationToken)
    {
        var options = _optionsAccessor.Value;

        var endpoint = ResolveContentUnderstandingEndpoint(options);
        if (string.IsNullOrWhiteSpace(endpoint))
        {
            return (false, null, null,
                "AzureAI:ContentUnderstandingEndpoint is not configured and could not be derived. Set AzureAI:ContentUnderstandingEndpoint to your Document Intelligence endpoint (for example: https://<resource>.cognitiveservices.azure.com).");
        }

        var modelId = string.IsNullOrWhiteSpace(options.ContentUnderstandingModelId)
            ? "prebuilt-layout"
            : options.ContentUnderstandingModelId;
        var apiVersion = string.IsNullOrWhiteSpace(options.ContentUnderstandingApiVersion)
            ? "2024-11-30"
            : options.ContentUnderstandingApiVersion;

        var analyzeUrl = $"{endpoint}/documentintelligence/documentModels/{Uri.EscapeDataString(modelId)}:analyze?api-version={Uri.EscapeDataString(apiVersion)}&outputContentFormat=markdown";

        var token = await _credential.GetTokenAsync(
            new TokenRequestContext(new[] { options.Scope ?? "https://cognitiveservices.azure.com/.default" }),
            cancellationToken);

        var client = _httpClientFactory.CreateClient("foundry");

        using var analyzeRequest = new HttpRequestMessage(HttpMethod.Post, analyzeUrl);
        analyzeRequest.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token.Token);
        analyzeRequest.Content = new ByteArrayContent(fileBytes);
        analyzeRequest.Content.Headers.ContentType = new MediaTypeHeaderValue(string.IsNullOrWhiteSpace(contentType) ? "application/octet-stream" : contentType);

        HttpResponseMessage analyzeResponse;
        try
        {
            analyzeResponse = await client.SendAsync(analyzeRequest, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            return (false, null, null, "Content Understanding network error: " + ex.Message);
        }

        if (!analyzeResponse.IsSuccessStatusCode && analyzeResponse.StatusCode != System.Net.HttpStatusCode.Accepted)
        {
            var errorBody = await analyzeResponse.Content.ReadAsStringAsync(cancellationToken);
            return (false, null, null, $"Content Understanding analyze failed ({(int)analyzeResponse.StatusCode}): {errorBody}");
        }

        var operationLocation = analyzeResponse.Headers.TryGetValues("operation-location", out var opValues)
            ? opValues.FirstOrDefault()
            : null;

        if (string.IsNullOrWhiteSpace(operationLocation))
        {
            // Some deployments can return the final payload immediately.
            var directBody = await analyzeResponse.Content.ReadAsStringAsync(cancellationToken);
            var directContent = ExtractDocumentContent(directBody);
            if (!string.IsNullOrWhiteSpace(directContent))
            {
                return (true, directContent, modelId, null);
            }

            return (false, null, null, "Content Understanding response did not include operation-location.");
        }

        for (var attempt = 0; attempt < 30; attempt++)
        {
            using var pollRequest = new HttpRequestMessage(HttpMethod.Get, operationLocation);
            pollRequest.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token.Token);

            HttpResponseMessage pollResponse;
            try
            {
                pollResponse = await client.SendAsync(pollRequest, cancellationToken);
            }
            catch (HttpRequestException ex)
            {
                return (false, null, null, "Content Understanding polling failed: " + ex.Message);
            }

            var pollBody = await pollResponse.Content.ReadAsStringAsync(cancellationToken);
            if (!pollResponse.IsSuccessStatusCode)
            {
                return (false, null, null, $"Content Understanding polling failed ({(int)pollResponse.StatusCode}): {pollBody}");
            }

            var status = ExtractStatus(pollBody);
            if (string.Equals(status, "succeeded", StringComparison.OrdinalIgnoreCase))
            {
                var content = ExtractDocumentContent(pollBody);
                if (string.IsNullOrWhiteSpace(content))
                {
                    return (false, null, null, "Content Understanding returned success but no extractable content.");
                }

                return (true, content, modelId, null);
            }

            if (string.Equals(status, "failed", StringComparison.OrdinalIgnoreCase))
            {
                return (false, null, null, "Content Understanding operation failed: " + pollBody);
            }

            await Task.Delay(1000, cancellationToken);
        }

        return (false, null, null, "Content Understanding polling timed out.");
    }

    private static string ResolveContentUnderstandingEndpoint(AzureAiOptions options)
    {
        if (!string.IsNullOrWhiteSpace(options.ContentUnderstandingEndpoint))
        {
            return options.ContentUnderstandingEndpoint.TrimEnd('/');
        }

        var sourceEndpoint = !string.IsNullOrWhiteSpace(options.ResponsesEndpoint)
            ? options.ResponsesEndpoint
            : !string.IsNullOrWhiteSpace(options.ChatCompletionsEndpoint)
                ? options.ChatCompletionsEndpoint
                : options.ImagesEndpoint;

        if (string.IsNullOrWhiteSpace(sourceEndpoint) || !Uri.TryCreate(sourceEndpoint, UriKind.Absolute, out var sourceUri))
        {
            return string.Empty;
        }

        var host = sourceUri.Host;
        if (host.EndsWith(".services.ai.azure.com", StringComparison.OrdinalIgnoreCase))
        {
            host = host.Replace(".services.ai.azure.com", ".cognitiveservices.azure.com", StringComparison.OrdinalIgnoreCase);
        }

        return $"{sourceUri.Scheme}://{host}";
    }

    private static string ExtractStatus(string json)
    {
        try
        {
            var node = JsonNode.Parse(json);
            return node?["status"]?.GetValue<string>() ?? string.Empty;
        }
        catch
        {
            return string.Empty;
        }
    }

    private static string ExtractDocumentContent(string json)
    {
        try
        {
            var node = JsonNode.Parse(json);

            var direct = node?["analyzeResult"]?["content"]?.GetValue<string>();
            if (!string.IsNullOrWhiteSpace(direct))
            {
                return direct;
            }

            var topLevel = node?["content"]?.GetValue<string>();
            if (!string.IsNullOrWhiteSpace(topLevel))
            {
                return topLevel;
            }

            var paragraphs = node?["analyzeResult"]?["paragraphs"]?.AsArray();
            if (paragraphs is not null)
            {
                var builder = new StringBuilder();
                foreach (var paragraph in paragraphs)
                {
                    var text = paragraph?["content"]?.GetValue<string>();
                    if (!string.IsNullOrWhiteSpace(text))
                    {
                        builder.AppendLine(text.Trim());
                    }
                }

                if (builder.Length > 0)
                {
                    return builder.ToString();
                }
            }

            return string.Empty;
        }
        catch
        {
            return string.Empty;
        }
    }
}
