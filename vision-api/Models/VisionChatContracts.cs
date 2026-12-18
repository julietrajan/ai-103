namespace vision_api.Models;

public sealed record ChatTurn(string Role, string Text, string? ImageUrl);
public sealed record VisionChatResponse(string reply, string model, DateTime createdAtUtc, string sessionId);
