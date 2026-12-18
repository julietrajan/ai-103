using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace vision_api.Services;

public static class ResponseParsing
{
    public static string ExtractAssistantText(string json)
    {
        try
        {
            var node = JsonNode.Parse(json);

            var outputText = node?["output_text"];
            if (outputText is not null)
            {
                if (outputText is JsonValue value && value.TryGetValue<string>(out var directText) && !string.IsNullOrWhiteSpace(directText))
                {
                    return directText;
                }
            }

            var sb = new StringBuilder();
            var outputs = node?["output"]?.AsArray();
            if (outputs is null) return string.Empty;

            foreach (var output in outputs)
            {
                var contentItems = output?["content"]?.AsArray();
                if (contentItems is null) continue;

                foreach (var item in contentItems)
                {
                    var type = item?["type"]?.GetValue<string>();
                    if (!string.Equals(type, "output_text", StringComparison.OrdinalIgnoreCase))
                    {
                        continue;
                    }

                    var textNode = item?["text"];
                    if (textNode is JsonValue textValue && textValue.TryGetValue<string>(out var textString) && !string.IsNullOrWhiteSpace(textString))
                    {
                        sb.AppendLine(textString.Trim());
                        sb.AppendLine();
                    }
                }
            }

            if (sb.Length > 0) return sb.ToString().Trim();

            return JsonSerializer.Serialize(node, new JsonSerializerOptions { WriteIndented = true });
        }
        catch
        {
            return string.Empty;
        }
    }

    public static string ExtractChatCompletionText(string json)
    {
        try
        {
            var node = JsonNode.Parse(json);
            var choice = node?["choices"]?[0];
            if (choice is null)
            {
                return ExtractAssistantText(json);
            }

            var contentNode = choice["message"]?["content"];
            if (contentNode is JsonValue value && value.TryGetValue<string>(out var directText))
            {
                return directText ?? string.Empty;
            }

            if (contentNode is JsonArray contentArray)
            {
                var parts = new List<string>();
                foreach (var item in contentArray)
                {
                    var text = item?["text"]?.GetValue<string>();
                    if (!string.IsNullOrWhiteSpace(text)) parts.Add(text);
                }

                if (parts.Count > 0) return string.Join(Environment.NewLine + Environment.NewLine, parts);
            }

            return string.Empty;
        }
        catch
        {
            return string.Empty;
        }
    }

    public static string ExtractGeneratedImageDataUrl(string json)
    {
        try
        {
            var node = JsonNode.Parse(json);
            var first = node?["data"]?[0];
            if (first is null) return string.Empty;

            var b64 = first?["b64_json"]?.GetValue<string>();
            if (!string.IsNullOrWhiteSpace(b64))
            {
                return "data:image/png;base64," + b64;
            }

            var url = first?["url"]?.GetValue<string>();
            if (!string.IsNullOrWhiteSpace(url))
            {
                return url;
            }

            return string.Empty;
        }
        catch
        {
            return string.Empty;
        }
    }
}
