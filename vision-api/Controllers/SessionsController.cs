using Microsoft.AspNetCore.Mvc;
using vision_api.Services;

namespace vision_api.Controllers;

[ApiController]
[Route("api/sessions")]
public sealed class SessionsController : ControllerBase
{
    private readonly SessionStore _sessionStore;

    public SessionsController(SessionStore sessionStore)
    {
        _sessionStore = sessionStore;
    }

    [HttpGet("{sessionId}/images/{imageName}")]
    public IActionResult GetSessionImage(string sessionId, string imageName)
    {
        var imagePath = _sessionStore.BuildSessionImagePath(sessionId, imageName);
        if (!System.IO.File.Exists(imagePath)) return NotFound();

        var contentType = ContentTypes.GetContentTypeFromExtension(Path.GetExtension(imagePath));
        var bytes = System.IO.File.ReadAllBytes(imagePath);
        return File(bytes, contentType);
    }

    [HttpGet("{sessionId}/history")]
    public async Task<IActionResult> GetHistory(string sessionId)
    {
        var history = await _sessionStore.LoadHistoryAsync(sessionId);
        return Ok(history);
    }
}
