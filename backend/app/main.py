from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.llm import LLMError, get_llm_client
from app.schemas import ConfigStatusResponse, LLMTestRequest, LLMTestResponse

settings = get_settings()

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}


@app.get("/config/status", response_model=ConfigStatusResponse)
def config_status() -> ConfigStatusResponse:
    """Return safe runtime LLM configuration status without exposing any secrets."""
    cfg = get_settings()
    return ConfigStatusResponse(
        provider=cfg.effective_provider,
        model="mock-reviewer-v1" if cfg.mock_mode else cfg.gemini_model,
        mock_mode=cfg.mock_mode,
        key_configured=cfg.key_configured,
    )


@app.post("/llm/test", response_model=LLMTestResponse)
def test_llm(payload: LLMTestRequest | None = Body(default=None)) -> LLMTestResponse:
    """Send a tiny test prompt through the active LLM client."""
    cfg = get_settings()
    request_data = payload or LLMTestRequest()
    try:
        client = get_llm_client(cfg)
        reply = client.generate_text(
            system="You are a helpful code review assistant.",
            prompt=request_data.prompt,
        )
    except LLMError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return LLMTestResponse(
        ok=True,
        provider=client.provider_name,
        model=client.model_name,
        mock_mode=cfg.mock_mode,
        reply=reply,
    )
