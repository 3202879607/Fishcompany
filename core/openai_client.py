"""Official Responses route directly with end-to-end TLS verification."""
import http.client
import json
import ssl
import keychain

MODEL="gpt-6.3-astra"
HOST="api.openai.com"


def request(prompt):
    from core.openai_response import parse
    if type(prompt) is not str or not prompt or len(prompt.encode())>2048:
        raise ValueError("unexpected input")
    body=json.dumps(dict(model=MODEL,input=prompt,store=False,stream=False,
                         tools=[],max_output_tokens=256))
    conn=http.client.HTTPSConnection(HOST,timeout=100,
                                     context=ssl.create_default_context())
    try:
        conn.connect()
        conn.request("POST","/v1/responses",body,headers={
            "Host":HOST,"Content-Type":"application/json",
            "Authorization":"Bearer "+keychain.openai()})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError(f"HTTP {response.status}")
        raw=response.read(1_000_001)
        if len(raw)>1_000_000:
            raise ValueError("oversized response")
        return parse(json.loads(raw),MODEL)
    finally:
        conn.close()
