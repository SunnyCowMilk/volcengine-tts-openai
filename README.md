# Volcengine TTS OpenAI-Compatible Server

将火山引擎 TTS 封装为 OpenAI 兼容的 API 服务。

## 快速部署

```bash
git clone <repo-url>
cd <repo>
cp .env.example .env
# 编辑 .env 填入凭证
docker-compose up -d
```

## 调用示例

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="your_api_key")
response = client.audio.speech.create(
    model="tts-1",
    voice="alloy",
    input="你好，世界！"
)
response.stream_to_file("output.mp3")
```

## 环境变量

| 变量 | 必填 | 说明 |
|------|------|------|
| VOLCENGINE_APPID | ✅ | 火山引擎 APP ID |
| VOLCENGINE_ACCESS_TOKEN | ✅ | 火山引擎 Access Token |
| API_KEY | ❌ | 可选的 API 密钥验证 |
| VOICE_MAPPING | ❌ | 音色映射 JSON |
| MODEL_MAPPING | ❌ | 模型映射 JSON |

## 默认音色映射

| OpenAI 名称 | 火山引擎音色 |
|-------------|-------------|
| alloy | zh_female_tianmeixiaoyuan_moon_bigtts |
| echo | zh_male_chunhou_moon_bigtts |
| fable | zh_female_shuangkuaisisi_moon_bigtts |
| onyx | zh_male_wennuanahu_moon_bigtts |
| nova | zh_female_gaolengyujie_moon_bigtts |
| shimmer | zh_female_sajiaonvyou_moon_bigtts |

也可以直接使用火山引擎原生音色名称。
