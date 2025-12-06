#!/usr/bin/env python3
"""
OpenAI-compatible TTS server wrapping Volcengine TTS API.

Usage:
    python server.py --appid YOUR_APPID --access_token YOUR_TOKEN

Environment variables (for Docker):
    VOLCENGINE_APPID, VOLCENGINE_ACCESS_TOKEN, API_KEY, VOICE_MAPPING, MODEL_MAPPING

Then call:
    POST http://localhost:8000/v1/audio/speech
    {
        "model": "tts-1",
        "voice": "alloy",
        "input": "你好，世界！"
    }
"""
import json
import logging
import os
import uuid
from typing import Optional

import websockets
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from protocols import MsgType, full_client_request, receive_message

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Volcengine TTS OpenAI-Compatible Server")

# Global config
CONFIG = {
    "appid": "",
    "access_token": "",
    "endpoint": "wss://openspeech.bytedance.com/api/v1/tts/ws_binary",
    "api_key": "",
    "voice_mapping": {},  # e.g. {"alloy": "zh_female_tianmeixiaoyuan_moon_bigtts"}
    "model_mapping": {},  # e.g. {"tts-1": "volcano_tts", "tts-1-hd": "volcano_icl"}
}

# Default voice/model mappings (OpenAI compatible names)
DEFAULT_VOICE_MAPPING = {
    "alloy": "zh_female_tianmeixiaoyuan_moon_bigtts",
    "echo": "zh_male_chunhou_moon_bigtts",
    "fable": "zh_female_shuangkuaisisi_moon_bigtts",
    "onyx": "zh_male_wennuanahu_moon_bigtts",
    "nova": "zh_female_gaolengyujie_moon_bigtts",
    "shimmer": "zh_female_sajiaonvyou_moon_bigtts",
}

DEFAULT_MODEL_MAPPING = {
    "tts-1": "volcano_tts",
    "tts-1-hd": "volcano_tts",
}


def load_config_from_env():
    """Load configuration from environment variables."""
    CONFIG["appid"] = os.getenv("VOLCENGINE_APPID", "")
    CONFIG["access_token"] = os.getenv("VOLCENGINE_ACCESS_TOKEN", "")
    CONFIG["endpoint"] = os.getenv(
        "VOLCENGINE_ENDPOINT", "wss://openspeech.bytedance.com/api/v1/tts/ws_binary"
    )
    CONFIG["api_key"] = os.getenv("API_KEY", "")

    # Load voice mapping from JSON string
    voice_mapping_str = os.getenv("VOICE_MAPPING", "")
    if voice_mapping_str:
        try:
            CONFIG["voice_mapping"] = json.loads(voice_mapping_str)
        except json.JSONDecodeError:
            logger.warning("Invalid VOICE_MAPPING JSON, using defaults")
            CONFIG["voice_mapping"] = DEFAULT_VOICE_MAPPING.copy()
    else:
        CONFIG["voice_mapping"] = DEFAULT_VOICE_MAPPING.copy()

    # Load model mapping from JSON string
    model_mapping_str = os.getenv("MODEL_MAPPING", "")
    if model_mapping_str:
        try:
            CONFIG["model_mapping"] = json.loads(model_mapping_str)
        except json.JSONDecodeError:
            logger.warning("Invalid MODEL_MAPPING JSON, using defaults")
            CONFIG["model_mapping"] = DEFAULT_MODEL_MAPPING.copy()
    else:
        CONFIG["model_mapping"] = DEFAULT_MODEL_MAPPING.copy()


async def verify_api_key(authorization: Optional[str] = Header(None)):
    """Verify API key if configured."""
    if not CONFIG["api_key"]:
        return
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    key = authorization.replace("Bearer ", "").strip()
    if key != CONFIG["api_key"]:
        raise HTTPException(status_code=401, detail="Invalid API key")


def resolve_voice(voice: str) -> str:
    """Resolve voice name using mapping or return as-is."""
    return CONFIG["voice_mapping"].get(voice, voice)


def resolve_model(model: str) -> str:
    """Resolve model name using mapping or return as-is."""
    return CONFIG["model_mapping"].get(model, model)


class TTSRequest(BaseModel):
    model: str = Field(default="tts-1", description="TTS model name")
    voice: str = Field(..., description="Voice name (e.g. alloy, echo, or raw volcengine voice)")
    input: str = Field(..., description="Text to convert to speech")
    response_format: str = Field(default="mp3", description="Audio format: mp3, wav, pcm, ogg")
    speed: float = Field(default=1.0, ge=0.25, le=4.0, description="Speech speed")


def get_cluster(voice: str, model: str) -> str:
    """Determine cluster based on voice type or model."""
    resolved_model = resolve_model(model)
    if resolved_model and resolved_model not in ["tts-1", "tts-1-hd"]:
        return resolved_model
    resolved_voice = resolve_voice(voice)
    if resolved_voice.startswith("S_"):
        return "volcano_icl"
    return "volcano_tts"


async def volcengine_tts(text: str, voice: str, cluster: str, encoding: str = "mp3") -> bytes:
    """Call Volcengine TTS API and return audio bytes."""
    headers = {"Authorization": f"Bearer;{CONFIG['access_token']}"}
    websocket = await websockets.connect(
        CONFIG["endpoint"], additional_headers=headers, max_size=10 * 1024 * 1024
    )
    try:
        request = {
            "app": {
                "appid": CONFIG["appid"],
                "token": CONFIG["access_token"],
                "cluster": cluster,
            },
            "user": {"uid": str(uuid.uuid4())},
            "audio": {"voice_type": voice, "encoding": encoding},
            "request": {
                "reqid": str(uuid.uuid4()),
                "text": text,
                "operation": "submit",
                "with_timestamp": "1",
                "extra_param": json.dumps({"disable_markdown_filter": False}),
            },
        }
        await full_client_request(websocket, json.dumps(request).encode())

        audio_data = bytearray()
        while True:
            msg = await receive_message(websocket)
            if msg.type == MsgType.FrontEndResultServer:
                continue
            elif msg.type == MsgType.AudioOnlyServer:
                audio_data.extend(msg.payload)
                if msg.sequence < 0:
                    break
            elif msg.type == MsgType.Error:
                raise RuntimeError(f"TTS error: {msg.payload.decode('utf-8', 'ignore')}")
            else:
                raise RuntimeError(f"Unexpected message: {msg}")

        if not audio_data:
            raise RuntimeError("No audio data received")
        return bytes(audio_data)
    finally:
        await websocket.close()


CONTENT_TYPE_MAP = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "pcm": "audio/pcm",
    "ogg": "audio/ogg",
}


@app.post("/v1/audio/speech")
async def create_speech(request: TTSRequest, _: None = Depends(verify_api_key)):
    """OpenAI-compatible TTS endpoint."""
    if not CONFIG["appid"] or not CONFIG["access_token"]:
        raise HTTPException(status_code=500, detail="Server not configured")

    resolved_voice = resolve_voice(request.voice)
    cluster = get_cluster(request.voice, request.model)
    encoding = request.response_format if request.response_format in CONTENT_TYPE_MAP else "mp3"

    try:
        audio_data = await volcengine_tts(
            text=request.input, voice=resolved_voice, cluster=cluster, encoding=encoding
        )
        return Response(content=audio_data, media_type=CONTENT_TYPE_MAP.get(encoding, "audio/mpeg"))
    except Exception as e:
        logger.exception("TTS failed")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/v1/models")
async def list_models(_: None = Depends(verify_api_key)):
    """List available models."""
    models = [{"id": m, "object": "model", "owned_by": "volcengine"} for m in CONFIG["model_mapping"]]
    if not models:
        models = [
            {"id": "volcano_tts", "object": "model", "owned_by": "volcengine"},
            {"id": "volcano_icl", "object": "model", "owned_by": "volcengine"},
        ]
    return {"object": "list", "data": models}


@app.get("/v1/voices")
async def list_voices(_: None = Depends(verify_api_key)):
    """List available voice mappings."""
    return {"voices": CONFIG["voice_mapping"]}


@app.on_event("startup")
async def startup_event():
    """Load config on startup if not already loaded."""
    if not CONFIG["appid"]:
        load_config_from_env()
    logger.info(f"Voice mappings: {list(CONFIG['voice_mapping'].keys())}")
    logger.info(f"Model mappings: {list(CONFIG['model_mapping'].keys())}")


def main():
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="OpenAI-compatible TTS server")
    parser.add_argument("--appid", default=os.getenv("VOLCENGINE_APPID", ""), help="Volcengine APP ID")
    parser.add_argument("--access_token", default=os.getenv("VOLCENGINE_ACCESS_TOKEN", ""), help="Access Token")
    parser.add_argument("--host", default="0.0.0.0", help="Server host")
    parser.add_argument("--port", type=int, default=8000, help="Server port")
    parser.add_argument("--endpoint", default=CONFIG["endpoint"], help="WebSocket endpoint")
    parser.add_argument("--api-key", default=os.getenv("API_KEY", ""), help="Optional API key")
    parser.add_argument("--voice-mapping", default="", help="Voice mapping JSON string")
    parser.add_argument("--model-mapping", default="", help="Model mapping JSON string")
    args = parser.parse_args()

    CONFIG["appid"] = args.appid
    CONFIG["access_token"] = args.access_token
    CONFIG["endpoint"] = args.endpoint
    CONFIG["api_key"] = args.api_key

    if args.voice_mapping:
        try:
            CONFIG["voice_mapping"] = json.loads(args.voice_mapping)
        except json.JSONDecodeError:
            CONFIG["voice_mapping"] = DEFAULT_VOICE_MAPPING.copy()
    else:
        CONFIG["voice_mapping"] = DEFAULT_VOICE_MAPPING.copy()

    if args.model_mapping:
        try:
            CONFIG["model_mapping"] = json.loads(args.model_mapping)
        except json.JSONDecodeError:
            CONFIG["model_mapping"] = DEFAULT_MODEL_MAPPING.copy()
    else:
        CONFIG["model_mapping"] = DEFAULT_MODEL_MAPPING.copy()

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
