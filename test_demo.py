from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="your-secret-key")
response = client.audio.speech.create(
    model="volcano_tts",
    voice="zh_male_yangguangqingnian_moon_bigtts",
    input="你好，世界！"
)
response.stream_to_file("output.mp3")
