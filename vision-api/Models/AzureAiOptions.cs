namespace vision_api.Models;

public sealed class AzureAiOptions
{
    public string ResponsesEndpoint { get; set; } = string.Empty;
    public string ChatCompletionsEndpoint { get; set; } = string.Empty;
    public string ImagesEndpoint { get; set; } = string.Empty;
    public string ContentUnderstandingEndpoint { get; set; } = string.Empty;
    public string ContentUnderstandingModelId { get; set; } = "prebuilt-layout";
    public string ContentUnderstandingApiVersion { get; set; } = "2024-11-30";
    public string Model { get; set; } = "gpt-5.4";
    public string ChatModel { get; set; } = "gpt-5.4";
    public string ImageModel { get; set; } = "gpt-image-2";
    public string Scope { get; set; } = "https://cognitiveservices.azure.com/.default";
}
