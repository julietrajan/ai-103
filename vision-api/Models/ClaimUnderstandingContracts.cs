namespace vision_api.Models;

public sealed record ClaimUnderstandingResponse(
    string SessionId,
    string AnswerMarkdown,
    string? ExtractedContentPreview,
    string ContentUnderstandingModel,
    DateTime CreatedAtUtc);

public sealed record ClaimExtractionContext(
    string ExtractedContent,
    string ContentUnderstandingModel,
    DateTime UpdatedAtUtc);
