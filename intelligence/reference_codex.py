"""Direct, ephemeral Codex CLI runs using this Mac's ChatGPT login. No relay or API key."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from functools import lru_cache

from .model import Unavailable


def executable():
    bundled=Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
    return shutil.which("codex") or (str(bundled) if bundled.is_file() else None)


def _env():
    return {k:os.environ[k] for k in ("PATH","HOME","USER","TMPDIR","LANG","CODEX_HOME","LC_ALL") if k in os.environ}


@lru_cache(maxsize=1)
def ready():
    if not executable():
        return False
    try:
        status=subprocess.run([executable(),"login","status"],capture_output=True,timeout=8,env=_env())
        return status.returncode==0 and b"chatgpt" in (status.stderr+status.stdout).lower()
    except (OSError,subprocess.TimeoutExpired):
        return False


def run(body):
    if not ready():
        raise Unavailable("请先在 Mac 上使用 ChatGPT 账号登录本机 Codex")
    with tempfile.TemporaryDirectory(prefix="reference-vision-") as directory:
        home=Path(directory)
        output=home/"result.json"
        args=[executable(),"exec","--ignore-user-config","--skip-git-repo-check","--ephemeral",
              "--sandbox","read-only","--cd",directory,"--model",body["model"],"-o",str(output),
              "-c",'model_reasoning_effort="' + body.get('reasoning_effort', 'medium') + '"',"-c",'web_search="disabled"',"-c",'approval_policy="never"']
        for feature in ("apps","shell_tool","unified_exec","computer_use","image_generation","multi_agent"):
            args.extend(["--disable",feature])
        prompt=[body["messages"][0]["content"],"只输出要求的 JSON 对象，禁止使用工具。附件按所列时刻顺序排列。"]
        content=body["messages"][1]["content"]
        if isinstance(content,str):
            prompt.append(content)
        else:
            for i,part in enumerate(content):
                if part["type"]=="text":
                    prompt.append(part["text"])
                else:
                    path=home/f"frame-{i:04d}.jpg"
                    path.write_bytes(base64.b64decode(part["image_url"]["url"].split(",",1)[1],validate=True))
                    args.extend(["--image",str(path)])
        args.append("-")
        try:
            result=subprocess.run(args,cwd=directory,input="\n".join(prompt).encode(),env=_env(),
                                  timeout=200,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            if result.returncode or not output.is_file():
                if b"usage limit" in result.stderr.lower() or b"quota" in result.stderr.lower():
                    raise Unavailable("本机 Codex 账号额度暂不可用，请查看账号用量")
                raise Unavailable("本机 Codex 未返回完整响应，请检查登录、网络和模型可用性")
            if output.stat().st_size>500000:
                raise Unavailable("本机 Codex 返回内容过长")
            answer=output.read_text().strip()
            if answer.startswith("```json") and answer.endswith("```"):
                answer=answer[7:-3].strip()
            return {"choices":[{"finish_reason":"stop","message":{"content":answer}}]}
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise Unavailable("本机 Codex 进程不可用或运行超时") from exc
