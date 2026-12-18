namespace vision_api.Models;

public sealed record AnalyzeImageResponse(string markdown, string model, DateTime createdAtUtc);
public sealed record GenerateComicRequest(string Concept, int PanelCount, string Level);
public sealed record GenerateComicResponse(string ImageDataUrl, string PromptUsed, string Model, DateTime CreatedAtUtc);
public sealed record GenerateGenericImageRequest(string Prompt, string? Audience, string? Style);
public sealed record GenerateGenericImageResponse(string ImageDataUrl, string PromptUsed, string Model, DateTime CreatedAtUtc);
