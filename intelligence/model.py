"""Text-only model routing. Offline traffic stays on the loopback interface."""
import ipaddress
import json
import os
import socket
from urllib import error, parse, request

class Unavailable(Exception):
    pass

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def local_url():
    base = os.environ.get("KIMI_LOCAL_URL","http://127.0.0.1:8000/v1").rstrip("/")
    u = parse.urlsplit(base)
    try:
        loopback = u.hostname == "localhost" or ipaddress.ip_address(u.hostname).is_loopback
    except ValueError:
        loopback = False
    if u.scheme not in ("http","https") or not loopback or u.username or u.password or u.query or u.fragment:
        raise Unavailable("离线 Kimi 服务必须使用本机回环地址")
    return base + "/chat/completions"

def post(url, body, key=None, local=False):
    headers = {"Content-Type":"application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = request.Request(url,data=json.dumps(body).encode(),headers=headers,method="POST")
    handlers = [NoRedirect()]
    if local:
        handlers.append(request.ProxyHandler({}))
    with request.build_opener(*handlers).open(req,timeout=90) as res:
        return json.loads(res.read(2000000))

def online():
    try:
        with socket.create_connection(("api.openai.com",443),timeout=3):
            return True
    except OSError:
        return False

def alternate_provider(credentials):
    from . import reference_vision
    return next((name for name in ("kimi", "deepseek") if reference_vision._secret(name, credentials)), None)


def route(probe=online, credentials=None):
    mode = os.environ.get("INTEL_MODEL_MODE","auto")
    if mode not in ("auto","online","offline"):
        raise Unavailable("INTEL_MODEL_MODE 必须为 auto、online 或 offline")
    if mode == "auto" and not os.environ.get("OPENAI_API_KEY"):
        provider = alternate_provider(credentials)
        if provider:
            return provider
        local_url()
        return "offline"
    use_online = mode=="online" or (mode=="auto" and probe())
    if use_online and not os.environ.get("OPENAI_API_KEY"):
        raise Unavailable("在线 GPT-6.2 缺少 OPENAI_API_KEY")
    if not use_online:
        local_url()
    return "online" if use_online else "offline"

def generate(prompt, *, transport=post, probe=online, selected=None, credentials=None):
    mode=os.environ.get("INTEL_MODEL_MODE","auto")
    selected = selected or route(probe, credentials)
    if selected in ("kimi", "deepseek"):
        from . import reference_vision
        key = reference_vision._secret(selected, credentials)
        if not key:
            raise Unavailable("在线模型缺少凭证")
        name = os.environ.get(f"INTEL_{selected.upper()}_TEXT_MODEL",
                              "kimi-k3.1-pro" if selected == "kimi" else "deepseek-flash")
        body = {"model": name, "messages": [{"role": "user", "content": prompt}], "max_tokens": 1600}
        try:
            response = transport(reference_vision._ENDPOINTS[selected][1], body, key)
            text = response["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise ValueError()
        except (ValueError, TypeError, KeyError, IndexError, OSError):
            raise Unavailable("在线模型未返回有效草稿，请核对调用记录") from None
        return dict(text=text, provider=selected, model=response.get("model", name), usage=response.get("usage") or {})
    if selected=="online":
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise Unavailable("在线 GPT-6.2 缺少 OPENAI_API_KEY")
        model = os.environ.get("OPENAI_MODEL","gpt-6.2-sol")
        if not model.startswith("gpt-6.2"):
            raise Unavailable("在线模型应为 GPT-6.2 系列")
        try:
            res = transport("https://api.openai.com/v1/responses",{"model":model,"input":prompt,"tools":[],"store":False,"max_output_tokens":1600},key)
        except error.HTTPError as err:
            raise Unavailable(f"OpenAI 返回 HTTP {err.code}") from err
        except (OSError, error.URLError) as err:
            if mode!="auto" or probe():
                raise Unavailable("OpenAI 请求未完成，请检查网络") from err
            return dict(local_generate(prompt,transport),cloud_request_unconfirmed=True)
        text = "\n".join(c["text"] for o in res.get("output",[]) for c in o.get("content",[]) if c.get("type")=="output_text")
        usage = res.get("usage") or {}
        if not text.strip() or res.get("status") not in (None,"completed"):
            raise Unavailable("OpenAI 未返回完整草稿")
        return {"text":text,"provider":"openai","model":res.get("model",model),"usage":usage}
    return local_generate(prompt,transport)

def local_generate(prompt,transport):
    model = os.environ.get("KIMI_LOCAL_MODEL","kimi-k2")
    url = local_url()
    try:
        res = transport(url,{"model":model,"messages":[{"role":"user","content":prompt}],"max_tokens":1600},os.environ.get("KIMI_LOCAL_KEY"),local=True)
        text = res["choices"][0]["message"]["content"]
        if not isinstance(text,str) or not text.strip():
            raise ValueError()
    except (ValueError,TypeError,KeyError,IndexError,OSError) as err:
        raise Unavailable("离线 Kimi 无法返回草稿，请检查本机推理服务和模型名") from err
    return {"text":text,"provider":"kimi_local","model":res.get("model",model),"usage":res.get("usage") or {}}
