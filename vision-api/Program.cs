using Azure.Core;
using Azure.Identity;
using vision_api.Services;

var builder = WebApplication.CreateBuilder(args);

builder.Services.Configure<vision_api.Models.AzureAiOptions>(builder.Configuration.GetSection("AzureAI"));
builder.Services.AddHttpClient("foundry");
builder.Services.AddSingleton<TokenCredential>(_ =>
    new DefaultAzureCredential(new DefaultAzureCredentialOptions
    {
        ExcludeInteractiveBrowserCredential = false
    }));
builder.Services.AddSingleton<SessionStore>();
builder.Services.AddSingleton<ContentUnderstandingService>();
builder.Services.AddControllers();

builder.Services.AddCors(options =>
{
    options.AddPolicy("ui", policy =>
    {
        policy
            .AllowAnyHeader()
            .AllowAnyMethod()
            .AllowAnyOrigin()
            .WithExposedHeaders("x-session-id");
    });
});

builder.Services.AddOpenApi();

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

app.UseHttpsRedirection();
app.UseCors("ui");
app.MapControllers();

app.Run();
