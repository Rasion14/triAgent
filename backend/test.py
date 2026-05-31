from openai import OpenAI


from dotenv import load_dotenv
import os
load_dotenv()



llm = OpenAI(
    api_key=os.getenv("LLM_API_KEY"),
    base_url=os.getenv("LLM_BASE_URL"),
)

response = llm.chat.completions.create(
    model=os.getenv("LLM_MODEL_ID"),
    messages=[
        {"role": "user", "content": "你是第几代版本的大模型？比qwen-max强吗？"}
    ]
)


print(response.choices[0].message.content)