FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY pyproject.toml setup.py ./
COPY protocols/ ./protocols/
RUN pip install --no-cache-dir -e .

# Copy server
COPY server.py ./

EXPOSE 8000

# Environment variables (override at runtime)
ENV VOLCENGINE_APPID=""
ENV VOLCENGINE_ACCESS_TOKEN=""
ENV VOLCENGINE_ENDPOINT="wss://openspeech.bytedance.com/api/v1/tts/ws_binary"
ENV API_KEY=""
ENV VOICE_MAPPING=""
ENV MODEL_MAPPING=""

CMD ["python", "server.py"]
