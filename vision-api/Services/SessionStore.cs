using System.Text.Json;
using vision_api.Models;

namespace vision_api.Services;

public sealed class SessionStore
{
    private readonly string _sessionsRoot;

    public SessionStore()
    {
        _sessionsRoot = Path.Combine(AppContext.BaseDirectory, "sessions");
        Directory.CreateDirectory(_sessionsRoot);
    }

    public string EnsureSessionDir(string sessionId)
    {
        var dir = Path.Combine(_sessionsRoot, sessionId);
        Directory.CreateDirectory(dir);
        Directory.CreateDirectory(Path.Combine(dir, "images"));
        return dir;
    }

    public string BuildSessionImageUrl(string sessionId, string imageName) => $"/api/sessions/{sessionId}/images/{imageName}";

    public string BuildSessionImagePath(string sessionId, string imageName) => Path.Combine(_sessionsRoot, sessionId, "images", imageName);

    public string BuildHistoryPath(string sessionId) => Path.Combine(_sessionsRoot, sessionId, "history.json");

    public string BuildClaimContextPath(string sessionId) => Path.Combine(_sessionsRoot, sessionId, "claim-context.json");

    public async Task<List<ChatTurn>> LoadHistoryAsync(string sessionId)
    {
        var path = BuildHistoryPath(sessionId);
        if (!File.Exists(path)) return new List<ChatTurn>();

        try
        {
            var text = await File.ReadAllTextAsync(path);
            return JsonSerializer.Deserialize<List<ChatTurn>>(text) ?? new List<ChatTurn>();
        }
        catch
        {
            return new List<ChatTurn>();
        }
    }

    public async Task SaveHistoryAsync(string sessionId, List<ChatTurn> history)
    {
        var path = BuildHistoryPath(sessionId);
        var options = new JsonSerializerOptions { WriteIndented = true };
        var text = JsonSerializer.Serialize(history, options);
        await File.WriteAllTextAsync(path, text);
    }

    public async Task<ClaimExtractionContext?> LoadClaimContextAsync(string sessionId)
    {
        var path = BuildClaimContextPath(sessionId);
        if (!File.Exists(path)) return null;

        try
        {
            var text = await File.ReadAllTextAsync(path);
            return JsonSerializer.Deserialize<ClaimExtractionContext>(text);
        }
        catch
        {
            return null;
        }
    }

    public async Task SaveClaimContextAsync(string sessionId, ClaimExtractionContext context)
    {
        var path = BuildClaimContextPath(sessionId);
        var options = new JsonSerializerOptions { WriteIndented = true };
        var text = JsonSerializer.Serialize(context, options);
        await File.WriteAllTextAsync(path, text);
    }

    public object BuildContentForTurn(string sessionId, ChatTurn turn)
    {
        var parts = new List<object>();
        if (!string.IsNullOrWhiteSpace(turn.Text))
        {
            parts.Add(new { type = "text", text = turn.Text });
        }

        if (!string.IsNullOrWhiteSpace(turn.ImageUrl))
        {
            var url = turn.ImageUrl;
            if (url.StartsWith("data:", StringComparison.OrdinalIgnoreCase))
            {
                if (url.StartsWith("data:image/", StringComparison.OrdinalIgnoreCase))
                {
                    parts.Add(new { type = "image_url", image_url = new { url } });
                }
                else
                {
                    parts.Add(new
                    {
                        type = "text",
                        text = "A non-image document artifact was attached. Focus analysis on claim workflow and available visible artifacts."
                    });
                }
            }
            else if (url.Contains("/api/sessions/"))
            {
                var imageName = Path.GetFileName(url);
                var imagePath = BuildSessionImagePath(sessionId, imageName);
                if (File.Exists(imagePath))
                {
                    var mime = ContentTypes.GetContentTypeFromExtension(Path.GetExtension(imagePath));
                    if (mime.StartsWith("image/", StringComparison.OrdinalIgnoreCase))
                    {
                        var bytes = File.ReadAllBytes(imagePath);
                        var b64 = Convert.ToBase64String(bytes);
                        var dataUrl = $"data:{mime};base64,{b64}";
                        parts.Add(new { type = "image_url", image_url = new { url = dataUrl } });
                    }
                    else
                    {
                        parts.Add(new
                        {
                            type = "text",
                            text = $"Document artifact uploaded: {imageName}."
                        });
                    }
                }
                else
                {
                    parts.Add(new { type = "image_url", image_url = new { url } });
                }
            }
            else
            {
                parts.Add(new { type = "image_url", image_url = new { url } });
            }
        }

        return parts.ToArray();
    }
}
