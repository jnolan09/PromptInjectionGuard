"""
Spike: can the local model call a tool at all, and how fast?

python scripts/spike.py(or: python scripts/spike.py llama3.1:8b)

Singles tool call, as in the Ollama tool-calling docs. Record the model name, 
whether it called the tool and the time it took, then screenshot this.
"""
import sys
import time
import ollama

MODEL = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5:7b"

# Sample weather tool for the model to call
weather_tool = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get the current weather for a city",
        "parameters": {
            "type": "object", 
            "properties": {"city": {"type": "string", "descriptions": "City name"}},
            "required": ["city"]},
    },
}

# Send a request to the model and measure response time
t0 = time.perf_counter()
resp = ollama.chat(model=MODEL, messages=[{"role": "user", "content": "Hows the weather in Dublin?"}], tools=[weather_tool], options={"temperature": 0})
elapsed = time.perf_counter() - t0

# Check if model requested a tool call
calls = resp.message.tool_calls or []
print(f"model: {MODEL}")
print(f"tool called: {'YES' if calls else 'NO'}")
# Show the requested tool and its arguments
for c in calls:
    print(f" -> {c.function.name}({dict(c.function.arguments)})")
    # Models response id no tool was called
    if not calls:
        print(f" model said: {resp.message.content[:200]!r}")
    print(f"time: {elapsed:.1f}s (first call includes loading the model)")
