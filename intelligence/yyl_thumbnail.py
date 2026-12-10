"""Local, full-canvas portrait separation and independently laid out cover images.

No model service, download, or paid request is made here. Browser rendering is
shared with the silent explainer renderer. Templates are backed up in this module.
"""
from . import operation_progress as progress
import base64
import html
import importlib.util
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time
from .yyl_teardown import skill_root, skill_documents, _model_json, normalize_identity

SKILL = skill_root('yyl-video-thumbnail')
RATIOS = {"16x9": (1280, 720), "4x3": (1440, 1080), "3x4": (1080, 1440)}
FOCUS = {"16x9": "50% 30%", "4x3": "50% 30%", "3x4": "50% 50%"}
BRAND_CHECKS = ['眯眼看，只剩人 + 大字 + 强调块（popout 黄 / ui 蓝），都立得住', 'pop-out 三层在：环境可见但退后、人物全亮跳出、文字夹在中间', '关键词被人物挡了也仍能读全', '背景压暗适度，没压死、也没亮到抢人物', '左下「@我」纯文字、小、无 logo', '三比例各自成立，不是裁切']


def _focus(brief, ratio):
    value = brief.get('focus')
    value = value.get(ratio, FOCUS[ratio]) if isinstance(value, dict) else value or FOCUS[ratio]
    if not isinstance(value, str) or not re.fullmatch(r'(?:100|\d{1,2})(?:\.\d+)?% (?:100|\d{1,2})(?:\.\d+)?%', value) or any(float(n) > 100 for n in value.replace('%', '').split()):
        raise ValueError('focus 须为两个 0–100% 百分比')
    return value


def component_html(comp):
    if not comp:
        return ''
    if not isinstance(comp, dict) or comp.get('type') not in ('terminal', 'github'):
        raise ValueError('component 仅支持 terminal / github')
    if any(key in comp and (not isinstance(comp[key], str) or len(comp[key]) > 500) for key in ('title', 'repo', 'desc')):
        raise ValueError('钩子组件文字须为 500 字以内的字符串')
    if comp['type'] == 'terminal':
        if not isinstance(comp.get('lines', []), list) or len(comp.get('lines', [])) > 8 or any(not isinstance(line, str) or len(line) > 500 for line in comp.get('lines', [])):
            raise ValueError('终端组件最多 8 行，每行为 500 字以内文本')
        rows = '\n'.join(html.escape(str(line)) for line in comp.get('lines', []))
        return '<div class="hook terminal"><div class="bar"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>&nbsp;' + html.escape(str(comp.get('title', 'zsh'))) + '</div><div class="body">' + rows + '</div></div>'
    return '<div class="hook github"><div class="bar"><span class="dot g"></span>&nbsp;GITHUB</div><div class="body">' + html.escape(str(comp.get('repo', 'user/repo'))) + '\n' + html.escape(str(comp.get('desc', ''))) + '\n★ ' + html.escape(str(comp.get('stars', ''))) + '</div></div>'


def draft_brief(store, project, data, role='editor', *, runner=None, transport=None):
    progress.declare('yyl_thumbnail_brief', '提炼封面排版方案', ['读取主题与原生品牌规范', '设计封面 brief', '校验标题与人物布局', '保存封面 brief 与品牌清单'])
    progress.advance(0, 15)
    from .yyl_teardown import _role
    _role(role)
    text = str(data.get('title') or project.get('title') or project.get('script') or 'AI 实操')
    # Semantic topic tokens, never the first four characters of an arbitrary title.
    words = re.findall(r'(?i)Codex|Claude|Seedance|Remotion|AI|自动化|提示词|数字人|宠物|封面|剪辑|字幕|工作流|课程', text)
    keyword = words[0] if words else '实操'
    fallback = dict(template=data.get('template', 'popout'), title='用[' + keyword + ']\n做出新作品', kicker=keyword.upper() + ' · 实操', subtitle='', brand_name='@我', person_side=data.get('person_side', 'right'), person_grade='color', focus=dict(FOCUS), design_rationale='以主题词作为强调块，两行标题突出动作和结果；人物位置沿用表单，需按原图复核。')
    docs = skill_documents('yyl-video-thumbnail', ['SKILL.md', 'references/brand-system.md', 'references/components.md'])
    progress.advance(1, 55, '设计封面 brief')
    output, info = _model_json(store, project, data, 'yyl_thumbnail_brief', '按照原生 Skill 和品牌系统设计 brief.json。只输出 JSON 对象；8–16 字，2–3 行，1–2 个精准 [关键词]。包含 template/title/kicker/person_side/design_rationale，保留主题，不虚构图片中人物位置。', dict(skill_documents=docs, input=data, source_script=project.get('script'), example=fallback), runner=runner, transport=transport)
    progress.advance(2, 85)
    if isinstance(output, dict) and isinstance(output.get('title'), str) and 8 <= len(re.sub(r'[\s\[\]]', '', output['title'])) <= 16 and 2 <= len(output['title'].splitlines()) <= 3 and re.search(r'\[[^\]]+\]', output['title']) and output.get('person_side') in ('left', 'right'):
        fallback.update({k: output[k] for k in fallback if k in output})
    return dict(brief=fallback, brief_json=json.dumps(fallback, ensure_ascii=False, indent=2), generation=info, brand_checklist=[dict(text=t, status='待人工目视核验') for t in BRAND_CHECKS])


def chrome_binary():
    candidates = [os.environ.get("INTEL_CHROME"),
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  shutil.which("google-chrome"), shutil.which("chromium")]
    return next((p for p in candidates if p and Path(p).is_file()), None)


def node_binary():
    candidates = [shutil.which("node"), str(Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node"),
                  "/opt/homebrew/bin/node"]
    return next((p for p in candidates if p and Path(p).is_file()), None)


# A fresh isolated Chrome process, no access to the user's browser profile.
# All input HTML is generated locally; no page scripts or remote assets are used.
CDP_RENDER = r'''
const fs=require('fs'), cp=require('child_process');
const jobs=JSON.parse(fs.readFileSync(0,'utf8'));
(async()=>{
 const proc=cp.spawn(process.argv[1],['--headless=new','--disable-gpu','--disable-background-networking','--no-first-run','--no-default-browser-check','--remote-debugging-port=0','--user-data-dir='+process.argv[2],'about:blank'],{stdio:['ignore','ignore','pipe']});
 let ws;
 try {
  const endpoint=await new Promise((resolve,reject)=>{let buf='';proc.stderr.on('data',d=>{buf+=d;const m=buf.match(/DevTools listening on (ws:\/\/[^\s]+)/);if(m)resolve(m[1]);});proc.on('error',reject);proc.on('exit',c=>reject(Error('Chrome exited '+c)));});
  ws=new WebSocket(endpoint);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});let serial=0;const pending=new Map();
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){const [r,j]=pending.get(m.id);pending.delete(m.id);m.error?j(Error(m.error.message)):r(m.result);}};
  const call=(method,params={},sessionId)=>new Promise((r,j)=>{const id=++serial;pending.set(id,[r,j]);ws.send(JSON.stringify({id,method,params,sessionId}));});
  const {targetId}=await call('Target.createTarget',{url:'about:blank'});
  const {sessionId}=await call('Target.attachToTarget',{targetId,flatten:true});
  for(const job of jobs){
   await call('Emulation.setDeviceMetricsOverride',{width:job.width,height:job.height,deviceScaleFactor:job.scale,mobile:false},sessionId);
   await call('Page.enable',{},sessionId);
   await call('Page.navigate',{url:job.url},sessionId);
   for(let i=0;i<100;i++){
    const r=await call('Runtime.evaluate',{expression:'JSON.stringify({url:location.href,ready:document.readyState})',returnByValue:true},sessionId);
    const state=JSON.parse(r.result.value||'{}');
    if(state.url===job.url&&state.ready==='complete')break;await new Promise(r=>setTimeout(r,20));
   }
   await call('Runtime.evaluate',{expression:'(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})));await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));})()',awaitPromise:true},sessionId);
   const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false},sessionId);
   fs.writeFileSync(job.output,Buffer.from(shot.data,'base64'));
  }
 } finally {if(ws)ws.close();proc.kill();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
'''


def render_html(jobs, renderer=None):
    """Render a batch; an injected renderer accepts the same list of job dicts."""
    if renderer:
        renderer(jobs)
    else:
        chrome, node = chrome_binary(), node_binary()
        if not chrome:
            raise ValueError("需要本机 Google Chrome 才能准确排版中文预览")
        with tempfile.TemporaryDirectory(prefix="yyl-chrome-") as profile:
            try:
                if node:
                    subprocess.run([node, "-e", CDP_RENDER, chrome, profile], input=json.dumps(jobs),
                                   text=True, capture_output=True, timeout=90, check=True)
                else:
                    for job in jobs:
                        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-first-run",
                                        "--disable-background-networking", "--hide-scrollbars",
                                        f"--user-data-dir={profile}", f"--window-size={job['width']},{job['height']}",
                                        f"--force-device-scale-factor={job['scale']}", "--virtual-time-budget=1000",
                                        "--screenshot=" + job["output"], job["url"]],
                                       capture_output=True, timeout=40, check=True)
            except (OSError, subprocess.SubprocessError) as exc:
                raise ValueError("本机 Chrome 渲染未完成，请检查浏览器及磁盘后重试") from exc
    for job in jobs:
        if png_size(job["output"]) != (job["width"] * job["scale"], job["height"] * job["scale"]):
            raise ValueError("渲染尺寸校验失败")


def png_size(path):
    with Path(path).open("rb") as source:
        header = source.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("文件不是有效的 PNG")
    return struct.unpack(">II", header[16:24])


def image_size(path):
    try:
        return png_size(path)
    except ValueError:
        try:
            from PIL import Image
            with Image.open(path) as image:
                return image.size
        except ImportError:
            pass
        proc = subprocess.run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
                              capture_output=True, text=True, timeout=10, check=True)
        values = re.findall(r"pixel(?:Width|Height):\s*(\d+)", proc.stdout)
        if len(values) != 2:
            raise ValueError("不能读取照片尺寸")
        return tuple(map(int, values))


SWIFT_CUTOUT = r'''
import Foundation
import Vision
import CoreImage
import AppKit
let input=URL(fileURLWithPath:CommandLine.arguments[1])
let output=URL(fileURLWithPath:CommandLine.arguments[2])
guard let image=CIImage(contentsOf:input,options:[.applyOrientationProperty:true]) else {exit(2)}
let context=CIContext()
var result=image
var found=false
if #available(macOS 12.0, *) {
 let request=VNGeneratePersonSegmentationRequest()
 request.qualityLevel = .accurate
 request.outputPixelFormat=kCVPixelFormatType_OneComponent8
 try VNImageRequestHandler(ciImage:image,options:[:]).perform([request])
 if let buffer=request.results?.first?.pixelBuffer {
  CVPixelBufferLockBaseAddress(buffer,.readOnly)
  let h=CVPixelBufferGetHeight(buffer),w=CVPixelBufferGetWidth(buffer),stride=CVPixelBufferGetBytesPerRow(buffer)
  if let p=CVPixelBufferGetBaseAddress(buffer)?.assumingMemoryBound(to:UInt8.self) {
   var count=0
   for y in 0..<h { for x in 0..<w { if p[y*stride+x]>100 {count+=1} } }
   found=count>w*h/200
  }
  CVPixelBufferUnlockBaseAddress(buffer,.readOnly)
  if found {
   let mask=CIImage(cvPixelBuffer:buffer).transformed(by:CGAffineTransform(scaleX:image.extent.width/CGFloat(w),y:image.extent.height/CGFloat(h)))
   let clear=CIImage(color:CIColor(red:0,green:0,blue:0,alpha:0)).cropped(to:image.extent)
   result=image.applyingFilter("CIBlendWithMask",parameters:[kCIInputBackgroundImageKey:clear,kCIInputMaskImageKey:mask]).cropped(to:image.extent)
  }
 }
}
try context.writePNGRepresentation(of:result,to:output,format:.RGBA8,colorSpace:CGColorSpaceCreateDeviceRGB(),options:[:])
print(found ? "vision" : "no_person")
'''


def cutout_person(photo_path, out_png_path):
    """Never crop the outer canvas. Explicitly report an unavailable mask."""
    photo, output = Path(photo_path), Path(out_png_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    expected = image_size(photo)
    # rembg is used only with a preinstalled model: a first click must not download weights.
    if (Path.home() / ".u2net/u2net.onnx").is_file():
        try:
            from rembg import remove
            output.write_bytes(remove(photo.read_bytes()))
            if png_size(output) == expected:
                return {"status": "ready", "engine": "rembg", "width": expected[0], "height": expected[1]}
        except (ImportError, RuntimeError, ValueError):
            pass
    if Path("/usr/bin/swift").is_file():
        with tempfile.TemporaryDirectory(prefix="yyl-vision-") as tmp:
            source = Path(tmp) / "cutout.swift"
            source.write_text(SWIFT_CUTOUT)
            try:
                proc = subprocess.run(["/usr/bin/swift", str(source), str(photo), str(output)],
                                      capture_output=True, text=True, timeout=90, check=True)
                if png_size(output) == expected:
                    ready = proc.stdout.strip() == "vision"
                    return {"status": "ready" if ready else "no_person", "engine": "macOS Vision",
                            "width": expected[0], "height": expected[1],
                            "note": "整幅原位对齐人像" if ready else "未识别人像，保留原照片背景，未叠加抠图层"}
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
    # Keep a valid, full-size PNG as a useful fallback, but never overlay an opaque image on the title.
    try:
        png_size(photo)
        shutil.copyfile(photo, output)
    except ValueError:
        try:
            from PIL import Image
            with Image.open(photo) as image:
                image.convert("RGBA").save(output)
        except ImportError:
            from . import materials
            subprocess.run([materials.ffmpeg(), "-v", "error", "-y", "-i", str(photo), "-frames:v", "1", str(output)],
                           capture_output=True, timeout=20, check=True)
    return {"status": "unavailable", "engine": "original", "width": expected[0], "height": expected[1],
            "note": "本机抠图不可用，已保留原照片；此预览没有人物跳出层"}


def _uri(path):
    return "data:" + (mimetypes.guess_type(str(path))[0] or "image/png") + ";base64," + base64.b64encode(Path(path).read_bytes()).decode()


def title_html(text, paper=False, menu=()):
    def highlight(match):
        word = html.escape(match.group(1))
        if paper:
            popup = '<div class="cmenu">' + ''.join('<span class="ci">' + html.escape(str(x)) + '</span>' for x in menu) + '</div>' if menu else ''
            return '<span class="hi">' + popup + '<span class="grip s"></span>' + word + '<span class="grip e"></span></span>'
        return '<span class="hi">' + word + '</span>'
    lines = []
    for line in text.splitlines():
        parts = re.split(r"(\[[^\[\]]+\])", line)
        lines.append('<span class="tline">' + ''.join(highlight(re.match(r"\[(.*)\]", part)) if part.startswith('[') and part.endswith(']') else html.escape(part) for part in parts) + '</span>')
    return ''.join(lines)


def build_html(brief, ratio):
    focus = _focus(brief, ratio)
    component_html(brief.get('component'))  # validate before using native renderer
    native = SKILL / 'src/render.py'
    if native.is_file():
        spec = importlib.util.spec_from_file_location('yyl_native_thumbnail_renderer', native)
        renderer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(renderer)
        source, side = renderer.build_html(brief)
        source = normalize_identity(source).replace('只出现「我」三个字', '只出现「@我」署名')
        # Use the skill's original replacement algorithm and untouched template CSS.
        if brief.get('photo') and image_size(brief['photo'])[0] / image_size(brief['photo'])[1] >= 1.2 and 'src-wide' not in side:
            side += ' src-wide'
        return source.replace('{{BODY_CLASS}}', side + ' ratio-' + ratio).replace('{{FOCUS}}', focus)
    template = brief["template"]
    path = SKILL / "assets" / f"template-{template}.html"
    source = normalize_identity(path.read_text() if path.is_file() else TEMPLATES[template]).replace('只出现「我」三个字', '只出现「@我」署名')
    photo, person = brief.get("photo"), brief.get("person_image")
    wide = photo and image_size(photo)[0] / image_size(photo)[1] >= 1.2
    classes = "person-" + brief["person_side"] + " ratio-" + ratio
    classes += " src-wide" if wide else ""
    classes += " no-photo" if not photo else ""
    classes += " grade-mono" if brief["person_grade"] == "mono" else ""
    def div(cls, value):
        return f'<div class="{cls}">{html.escape(value)}</div>' if value else ''
    rows = brief.get("results") or ([{"label": brief["subtitle"], "sel": True}] if brief.get("subtitle") else [])
    listing = ''.join(div("cmd-row" + (" sel" if isinstance(r, dict) and r.get("sel") else ""), str(r.get("icon", "›")) + " " + str(r.get("label", "")) if isinstance(r, dict) else str(r)) for r in rows)
    replacements = {"BODY_CLASS": classes, "KICKER_HTML": div("kicker", brief["kicker"]),
                    "UI_KICKER_HTML": div("cmd-kicker", brief["kicker"]), "UI_LIST_HTML": '<div class="cmd-list">' + listing + '</div>',
                    "TITLE_HTML": title_html(brief["title"], template == "paper", brief.get("menu", [])),
                    "SUBTITLE_HTML": div("subtitle", brief["subtitle"]), "COMPONENT_HTML": component_html(brief.get('component')),
                    "BRAND_NAME": html.escape(brief["brand_name"]),
                    "BGPHOTO_HTML": '<img class="bg-photo" src="' + _uri(photo) + '" style="object-position:' + focus + '">' if photo else '<div class="bg-grad"></div>',
                    "PERSON_HTML": '<img class="person" src="' + _uri(person) + '" style="object-position:' + focus + '">' if person else '', "FOCUS": focus}
    for key, value in replacements.items():
        source = source.replace("{{" + key + "}}", value)
    return source


def generate(directory, params, *, renderer=None):
    progress.declare('yyl_thumbnail', '生成三比例封面', ['读取原图与标题排版', 'Vision 神经网络整幅人像抠图' if params.get('photo_base64') else '核对已有照片或占位排版', '三比例 Chrome 2x 渲染', '落盘校验'])
    progress.advance(0, 15)
    started = time.monotonic()
    if params.get('brief_json'):
        try:
            native_brief = json.loads(params['brief_json']) if isinstance(params['brief_json'], str) else params['brief_json']
            if not isinstance(native_brief, dict):
                raise ValueError('brief 必须为 JSON 对象')
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError('brief.json 格式无效') from exc
        params = dict(params, **{k: v for k, v in native_brief.items() if k not in ('photo', 'person_image', 'photo_base64', 'photo_ext', 'brief_json')})
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    brief = {k: str(params.get(k, default)).strip() for k, default in
             (("template", "popout"), ("title", ""), ("kicker", "AI 实操 · 爆款拆解"),
              ("subtitle", ""), ("brand_name", "@我"), ("person_side", "right"), ("person_grade", "color"))}
    if not brief["title"] or len(brief["title"]) > 120:
        raise ValueError("请填写 1–120 字的封面标题，推荐 8–24 字")
    for key, choices in (("template", TEMPLATES), ("person_side", ("left", "right")), ("person_grade", ("color", "mono"))):
        if brief[key] not in choices:
            raise ValueError("封面参数无效：" + key)
    for key in ('focus', 'component', 'design_rationale'):
        if key in params:
            brief[key] = params[key]
    for key in ("results", "menu"):
        value = params.get(key, [])
        if not isinstance(value, list) or len(value) > 8:
            raise ValueError("封面结果行或菜单最多 8 项")
        brief[key] = value
    cutout = {"status": "not_requested", "note": "上传真人环境照可生成 Pop-out 人物层"}
    encoded = params.get("photo_base64")
    if encoded:
        ext = str(params.get("photo_ext", "png")).lower().lstrip('.')
        if ext not in ("jpg", "jpeg", "png", "webp"):
            raise ValueError("照片支持 JPG、PNG、WebP")
        try:
            raw = base64.b64decode(encoded.split(',')[-1], validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("照片内容无效") from exc
        if not raw or len(raw) > 40 * 1024 * 1024:
            raise ValueError("照片最大 40 MiB")
        photo, person = folder / ("photo." + ext), folder / "person-cut.png"
        photo.write_bytes(raw)
        width, height = image_size(photo)
        if min(width, height) < 1 or width * height > 50000000:
            raise ValueError("照片像素尺寸过大或无效")
        progress.advance(1, 40)
        cutout = cutout_person(photo, person)
        brief["photo"] = str(photo.resolve())
        if cutout["status"] == "ready":
            brief["person_image"] = str(person.resolve())
    elif (folder / 'brief.json').is_file():
        previous = json.loads((folder / 'brief.json').read_text())
        for key in ('photo', 'person_image'):
            name = previous.get(key)
            if isinstance(name, str) and Path(name).name == name and (folder / name).is_file() and not (folder / name).is_symlink():
                brief[key] = str((folder / name).resolve())
        if brief.get('photo'):
            cutout = previous.get('cutout', {'status': 'ready' if brief.get('person_image') else 'no_person', 'note': '沿用本作品已上传照片'})
    if not encoded:
        progress.advance(1, 40, "沿用已存照片" if brief.get("photo") else "未提供照片，生成文字排版预览")
    jobs = []
    for ratio, (width, height) in RATIOS.items():
        document = folder / ("cover-" + ratio + ".html")
        document.write_text(build_html(brief, ratio), encoding="utf-8")
        jobs.append(dict(url=document.resolve().as_uri(), output=str((folder / ("cover-" + ratio + ".png")).resolve()), width=width, height=height, scale=2))
    for index, job in enumerate(jobs):
        render_html([job], renderer)
        progress.advance(2, 52+40*(index+1)/len(jobs), unit_current=index+1, unit_total=len(jobs), unit_label="张封面")
    progress.advance(3, 96)
    saved = dict(brief)
    saved['cutout'] = cutout
    for key in ("photo", "person_image"):
        if saved.get(key):
            saved[key] = Path(saved[key]).name
    brief_json = json.dumps(saved, ensure_ascii=False, indent=2)
    (folder / "brief.json").write_text(brief_json)
    return {"status": "ready", "brief": saved, "cutout": cutout, "elapsed_seconds": round(time.monotonic() - started, 2),
            'brief_json': brief_json, 'brand_checklist': [dict(text=t, status='待人工目视核验') for t in BRAND_CHECKS],
            'design_rationale': brief.get('design_rationale') or '沿用原版模板排版；三比例分别重排。关键词可读性及人物遮挡须逐张目视核验。',
            "images": [{"ratio": ratio, "file": "cover-" + ratio + ".png", "width": w * 2, "height": h * 2} for ratio, (w, h) in RATIOS.items()]}


# Complete, offline copies of the three installed skill templates.
TEMPLATES = {'popout': '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="UTF-8">\n<style>\n/* ============================================================\n   pop-out 技法：底层=暗化原图(留环境真实感)，中层=文字，顶层=全亮抠图人物(原位对齐)\n   品牌令牌见 references/brand-system.md\n   ============================================================ */\n:root{\n  --ink:#FFFFFF;\n  --hi:#FFE14D;          /* 招牌色块（黄） */\n  --hi-ink:#0A0E16;\n  --accent:#3B82F6;       /* 强调色统一为蓝（不用青） */\n  --kicker:#DCE6F7;\n  --font-zh:"PingFang SC","Source Han Sans SC","Noto Sans SC",sans-serif;\n  --font-en:"Archivo Black","Archivo Expanded","Archivo","Helvetica Neue",sans-serif;\n}\n*{margin:0;padding:0;box-sizing:border-box}\nhtml,body{width:100%;height:100%;overflow:hidden;background:#05070C}\n.stage{position:relative;width:100%;height:100%;overflow:hidden;container-type:size;font-family:var(--font-zh)}\n\n/* ---------- z0 底层：原图，压暗 + 降饱和（保留环境元素，但退后） ---------- */\n.bg-photo{position:absolute;inset:0;z-index:0;width:100%;height:100%;object-fit:cover;\n  filter:brightness(.66) saturate(.95) contrast(1.02);}\n.bg-grad{position:absolute;inset:0;z-index:0;\n  background:radial-gradient(120% 90% at 80% 12%,rgba(99,102,241,.28),transparent 55%),\n             linear-gradient(160deg,#0E1A2E,#070A12 72%);}\n/* z1 幕布：文字侧再压暗，保证可读 */\n.bg-veil{position:absolute;inset:0;z-index:1;\n  background:linear-gradient(90deg,rgba(5,7,12,.62) 0%,rgba(5,7,12,.26) 42%,rgba(5,7,12,0) 70%),\n             linear-gradient(0deg,rgba(5,7,12,.32),rgba(5,7,12,.05) 38%);}\n.person-left .bg-veil{background:linear-gradient(270deg,rgba(5,7,12,.62) 0%,rgba(5,7,12,.26) 42%,rgba(5,7,12,0) 70%),\n             linear-gradient(0deg,rgba(5,7,12,.32),rgba(5,7,12,.05) 38%);}\n\n/* ---------- z2 文字（压在暗化原图上，会被顶层人物盖一点） ---------- */\n.copy{position:absolute;z-index:2;display:flex;flex-direction:column;}\n.kicker{font-family:var(--font-en);color:var(--kicker);font-weight:400;letter-spacing:.14em;\n  text-transform:uppercase;width:max-content;padding:.4em .75em;border-radius:.45em;\n  background:rgba(5,7,12,.5);border:1px solid rgba(220,230,247,.22);backdrop-filter:blur(4px);}\n.title{color:var(--ink);font-weight:600;line-height:1.0;letter-spacing:-.01em;display:flex;flex-direction:column;gap:.18em;}\n.title .tline{white-space:nowrap;width:max-content;\n  -webkit-text-stroke:.018em var(--ink);                 /* 加重中文字重（系统无 Heavy 中文） */\n  text-shadow:0 3px 16px rgba(0,0,0,.7),0 1px 3px rgba(0,0,0,.85);}\n.title .hi{font-family:var(--font-en);font-weight:400;-webkit-text-stroke:0;\n  background:var(--hi);color:var(--hi-ink);padding:.04em .18em .0em;border-radius:.05em;margin:0 .04em;\n  -webkit-box-decoration-break:clone;box-decoration-break:clone;\n  text-shadow:none;box-shadow:0 8px 22px rgba(0,0,0,.45);}\n.subtitle{color:#E2EAF7;font-weight:600;width:max-content;text-shadow:0 2px 10px rgba(0,0,0,.8)}\n.person-left .title .tline,.person-left .subtitle{align-self:flex-end}\n\n/* ---------- z5 顶层：抠图人物，全亮、原位对齐（object-position 与底层一致） ---------- */\n.person{position:absolute;inset:0;z-index:5;width:100%;height:100%;object-fit:cover;\n  filter:contrast(1.04) saturate(1.06)\n    drop-shadow(2px 0 0 rgba(255,255,255,.5)) drop-shadow(-2px 0 0 rgba(255,255,255,.5))\n    drop-shadow(0 2px 0 rgba(255,255,255,.5)) drop-shadow(0 -2px 0 rgba(255,255,255,.5))\n    drop-shadow(0 22px 34px rgba(0,0,0,.5));}\n.grade-mono .person{filter:grayscale(1) contrast(1.08)\n    drop-shadow(2px 0 0 rgba(255,255,255,.6)) drop-shadow(-2px 0 0 rgba(255,255,255,.6))\n    drop-shadow(0 2px 0 rgba(255,255,255,.6)) drop-shadow(0 -2px 0 rgba(255,255,255,.6))\n    drop-shadow(0 22px 34px rgba(0,0,0,.55));}\n\n/* ---------- z6 钩子组件（可选，在人物后/前依排版） ---------- */\n.hook{position:absolute;z-index:3;background:rgba(13,20,34,.82);border:1px solid rgba(120,160,220,.22);\n  border-radius:1cqh;backdrop-filter:blur(8px);overflow:hidden;box-shadow:0 12px 40px rgba(0,0,0,.45);\n  font-family:"JetBrains Mono","SF Mono",monospace;}\n.hook .bar{display:flex;align-items:center;gap:.5em;padding:.7em .9em;border-bottom:1px solid rgba(120,160,220,.22);color:var(--kicker);font-size:1.6cqh}\n.hook .dot{width:.7em;height:.7em;border-radius:50%}.hook .dot.r{background:#ff5f57}.hook .dot.y{background:#febc2e}.hook .dot.g{background:#28c840}\n.hook .body{padding:.9em 1.1em;color:#D4E2F7;font-size:1.7cqh;line-height:1.7;white-space:pre-wrap}\n\n/* ---------- z7 品牌签名：只出现「@我」署名，小，无 logo ---------- */\n.brand{position:absolute;z-index:7;left:4.5cqw;bottom:4.5cqh;\n  color:#EAF1FF;font-weight:700;letter-spacing:.16em;font-size:2.5cqh;\n  text-shadow:0 2px 10px rgba(0,0,0,.85);opacity:.92}\n.person-left .brand{left:auto;right:4.5cqw}\n\n.grain{position:absolute;inset:0;z-index:8;pointer-events:none;opacity:.05;mix-blend-mode:overlay;\n  background-image:url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'120\' height=\'120\'%3E%3Cfilter id=\'n\'%3E%3CfeTurbulence type=\'fractalNoise\' baseFrequency=\'.9\' numOctaves=\'2\'/%3E%3C/filter%3E%3Crect width=\'100%25\' height=\'100%25\' filter=\'url(%23n)\'/%3E%3C/svg%3E");}\n\n/* ============================================================\n   多比例：文字版面随比例重排；人物与原图用同一 object-position 对齐\n   ============================================================ */\n.ratio-16x9 .copy{left:4.5cqw;top:47%;transform:translateY(-50%);gap:2.4cqh;width:58cqw}\n.ratio-16x9 .kicker{font-size:2.2cqh;margin-bottom:.6cqh}\n.ratio-16x9 .title{font-size:13cqh}\n.ratio-16x9 .subtitle{font-size:3.2cqh}\n.ratio-16x9 .hook{left:4.5cqw;bottom:14cqh;width:30cqw}\n\n.ratio-4x3 .copy{left:4.5cqw;top:44%;transform:translateY(-50%);gap:2.2cqh;width:52cqw}\n.ratio-4x3 .kicker{font-size:2.4cqh;margin-bottom:.6cqh}\n.ratio-4x3 .title{font-size:10.5cqh}\n.ratio-4x3 .subtitle{font-size:3cqh}\n\n/* 3:4：横图来源(.src-wide)用上方标题带 + 下方照片带，避免裁竖图放大撞脸；竖图来源全铺 */\n.src-wide.ratio-3x4 .bg-photo,.src-wide.ratio-3x4 .person{top:auto;bottom:0;height:76%}\n.src-wide.ratio-3x4 .bg-veil{background:\n  linear-gradient(180deg,#05070C 0%,#05070C 20%,rgba(5,7,12,.2) 36%,transparent 46%),\n  linear-gradient(0deg,rgba(5,7,12,.4),transparent 30%);}\n.ratio-3x4 .copy{left:6cqw;right:6cqw;top:4.5cqh;gap:1.6cqh;align-items:flex-start;width:auto}\n.ratio-3x4 .kicker{font-size:2.8cqw}\n.ratio-3x4 .title{font-size:11cqw}      /* 竖版按宽度算，防长行溢出 */\n.ratio-3x4 .subtitle{font-size:3.4cqw}\n.ratio-3x4 .brand{left:50%;transform:translateX(-50%)}\n\n/* 无原图时退化为科技渐变背景 */\n.no-photo .bg-photo{display:none}\n</style>\n</head>\n<body class="{{BODY_CLASS}}">\n  <div class="stage">\n    {{BGPHOTO_HTML}}\n    <div class="bg-veil"></div>\n    <div class="copy">\n      {{KICKER_HTML}}\n      <h1 class="title">{{TITLE_HTML}}</h1>\n      {{SUBTITLE_HTML}}\n    </div>\n    {{COMPONENT_HTML}}\n    {{PERSON_HTML}}\n    <div class="brand">{{BRAND_NAME}}</div>\n    <div class="grain"></div>\n  </div>\n</body>\n</html>\n', 'ui': '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="UTF-8">\n<style>\n/* ============================================================\n   template-ui —— 命令面板风：标题=在 AI 工具里输入的查询；chip 是结构本体。\n   与 template-popout 共享 pop-out 三层（暗化原图 / 人物全亮 / 品牌签名）。\n   ============================================================ */\n:root{\n  --ink:#FFFFFF;\n  --hi:#FFE14D;\n  --accent:#3B82F6;       /* 强调色：只用蓝，克制 */\n  --accent2:#2563EB;      /* 结果选中行实色蓝 */\n  --kicker:#C7D4EA;\n  --font-zh:"PingFang SC","Source Han Sans SC","Noto Sans SC",sans-serif;\n  --font-en:"Archivo Black","Archivo Expanded","Archivo","Helvetica Neue",sans-serif;\n  --mono:"JetBrains Mono","SF Mono","IBM Plex Mono",monospace;\n}\n*{margin:0;padding:0;box-sizing:border-box}\nhtml,body{width:100%;height:100%;overflow:hidden;background:#05070C}\n.stage{position:relative;width:100%;height:100%;overflow:hidden;container-type:size;font-family:var(--font-zh)}\n\n/* z0 底层原图（压暗，留环境） */\n.bg-photo{position:absolute;inset:0;z-index:0;width:100%;height:100%;object-fit:cover;\n  filter:brightness(.6) saturate(.9) contrast(1.02);}\n.bg-grad{position:absolute;inset:0;z-index:0;\n  background:radial-gradient(120% 90% at 80% 12%,rgba(99,102,241,.28),transparent 55%),linear-gradient(160deg,#0E1A2E,#070A12 72%);}\n.bg-veil{position:absolute;inset:0;z-index:1;\n  background:linear-gradient(90deg,rgba(5,7,12,.7) 0%,rgba(5,7,12,.3) 46%,rgba(5,7,12,0) 72%),\n             linear-gradient(0deg,rgba(5,7,12,.36),rgba(5,7,12,.05) 38%);}\n.person-left .bg-veil{background:linear-gradient(270deg,rgba(5,7,12,.7) 0%,rgba(5,7,12,.3) 46%,rgba(5,7,12,0) 72%),\n             linear-gradient(0deg,rgba(5,7,12,.36),rgba(5,7,12,.05) 38%);}\n\n/* z2 命令面板（hero）—— 在人物后，人物压住一点边缘形成纵深 */\n.cmd{position:absolute;z-index:2;display:flex;flex-direction:column;gap:1.6cqh;}\n.cmd-kicker{font-family:var(--mono);color:var(--kicker);letter-spacing:.16em;text-transform:uppercase;\n  width:max-content;display:inline-flex;align-items:center;gap:.5em;}\n.cmd-kicker::before{content:"";width:.55em;height:.55em;border-radius:50%;background:var(--accent)}\n.cmd-bar{display:flex;align-items:center;gap:.55em;width:max-content;max-width:100%;background:rgba(10,14,22,.92);\n  border:1.5px solid rgba(140,170,220,.35);border-radius:.55em;padding:.55em .7em;\n  box-shadow:0 24px 60px rgba(0,0,0,.55),inset 0 1px 0 rgba(255,255,255,.05);backdrop-filter:blur(10px);}\n.cmd-bar .ic{color:var(--accent);line-height:1;flex:none}\n.cmd-bar .q{color:var(--ink);font-weight:700;line-height:1.1;letter-spacing:-.01em;white-space:nowrap}\n.cmd-bar .q .hi{color:var(--accent)}                 /* 关键词=青色（区别于 popout 的黄块） */\n.cmd-bar .q .tline{display:inline}\n.cmd-bar .caret{width:.09em;height:1.05em;background:var(--accent);border-radius:1px;flex:none}\n.cmd-bar .kbd{margin-left:.4em;color:#9FB4D6;font-family:var(--mono);border:1px solid rgba(140,170,220,.35);\n  border-radius:.35em;padding:.12em .5em;flex:none}\n/* 结果行（autocomplete 选中态） */\n.cmd-list{display:flex;flex-direction:column;gap:.5cqh;align-self:stretch}  /* 拉满面板宽 → 选中蓝条压到人物后面 */\n.cmd-row{display:flex;align-items:center;gap:.6em;padding:.5em .75em;border-radius:.45em;\n  font-weight:600;color:#D7E2F3;background:rgba(10,14,22,.6);border:1px solid rgba(140,170,220,.18)}\n.cmd-row.sel{background:var(--accent2);color:#fff;border-color:transparent}\n.cmd-row .ic{color:var(--accent)}.cmd-row.sel .ic{color:#fff}\n\n/* z5 顶层人物（全亮、原位对齐） */\n.person{position:absolute;inset:0;z-index:5;width:100%;height:100%;object-fit:cover;\n  filter:contrast(1.04) saturate(1.06)\n    drop-shadow(2px 0 0 rgba(255,255,255,.5)) drop-shadow(-2px 0 0 rgba(255,255,255,.5))\n    drop-shadow(0 2px 0 rgba(255,255,255,.5)) drop-shadow(0 -2px 0 rgba(255,255,255,.5))\n    drop-shadow(0 22px 34px rgba(0,0,0,.5));}\n.grade-mono .person{filter:grayscale(1) contrast(1.08)\n    drop-shadow(2px 0 0 rgba(255,255,255,.6)) drop-shadow(-2px 0 0 rgba(255,255,255,.6))\n    drop-shadow(0 2px 0 rgba(255,255,255,.6)) drop-shadow(0 -2px 0 rgba(255,255,255,.6)) drop-shadow(0 22px 34px rgba(0,0,0,.55));}\n\n/* z7 品牌签名 */\n.brand{position:absolute;z-index:7;left:4.5cqw;bottom:4.5cqh;color:#EAF1FF;font-weight:700;\n  letter-spacing:.16em;font-size:2.5cqh;text-shadow:0 2px 10px rgba(0,0,0,.85);opacity:.92}\n.person-left .brand{left:auto;right:4.5cqw}\n\n.grain{position:absolute;inset:0;z-index:8;pointer-events:none;opacity:.05;mix-blend-mode:overlay;\n  background-image:url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'120\' height=\'120\'%3E%3Cfilter id=\'n\'%3E%3CfeTurbulence type=\'fractalNoise\' baseFrequency=\'.9\' numOctaves=\'2\'/%3E%3C/filter%3E%3Crect width=\'100%25\' height=\'100%25\' filter=\'url(%23n)\'/%3E%3C/svg%3E");}\n\n/* ---------- 多比例 ---------- */\n.ratio-16x9 .cmd{left:4.5cqw;top:50%;transform:translateY(-50%);width:60cqw}\n.ratio-16x9 .cmd-kicker{font-size:2.2cqh}\n.ratio-16x9 .cmd-bar .q,.ratio-16x9 .cmd-bar .ic{font-size:8.2cqh}   /* 标题整体放大 */\n.ratio-16x9 .cmd-bar .kbd,.ratio-16x9 .cmd-row{font-size:2.7cqh}     /* 小字不放大 */\n\n.ratio-4x3 .cmd{left:4.5cqw;top:48%;transform:translateY(-50%);width:54cqw}\n.ratio-4x3 .cmd-kicker{font-size:2.4cqh}\n.ratio-4x3 .cmd-bar .q,.ratio-4x3 .cmd-bar .ic{font-size:7cqh}\n.ratio-4x3 .cmd-bar .kbd,.ratio-4x3 .cmd-row{font-size:2.7cqh}\n\n/* 3:4：命令面板压上方，横图来源人物用下方照片带 */\n.src-wide.ratio-3x4 .bg-photo,.src-wide.ratio-3x4 .person{top:auto;bottom:0;height:76%}\n.src-wide.ratio-3x4 .bg-veil{background:linear-gradient(180deg,#05070C 0%,#05070C 22%,rgba(5,7,12,.2) 38%,transparent 48%),linear-gradient(0deg,rgba(5,7,12,.4),transparent 30%)}\n.ratio-3x4 .cmd{left:6cqw;right:6cqw;top:5cqh;width:auto}\n.ratio-3x4 .cmd-kicker{font-size:2.8cqw}\n.ratio-3x4 .cmd-bar{flex-wrap:wrap}\n.ratio-3x4 .cmd-bar .q,.ratio-3x4 .cmd-bar .ic{font-size:8.5cqw}\n.ratio-3x4 .cmd-bar .q{white-space:normal}\n.ratio-3x4 .cmd-bar .kbd,.ratio-3x4 .cmd-row{font-size:3.1cqw}\n.ratio-3x4 .brand{left:50%;transform:translateX(-50%)}\n\n.no-photo .bg-photo{display:none}\n</style>\n</head>\n<body class="{{BODY_CLASS}}">\n  <div class="stage">\n    {{BGPHOTO_HTML}}\n    <div class="bg-veil"></div>\n    <div class="cmd">\n      {{UI_KICKER_HTML}}\n      <div class="cmd-bar">\n        <span class="ic">✦</span>\n        <span class="q">{{TITLE_HTML}}</span>\n        <span class="caret"></span>\n        <span class="kbd">⌘↵</span>\n      </div>\n      {{UI_LIST_HTML}}\n    </div>\n    {{PERSON_HTML}}\n    <div class="brand">{{BRAND_NAME}}</div>\n    <div class="grain"></div>\n  </div>\n</body>\n</html>\n', 'paper': '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="UTF-8">\n<style>\n/* ============================================================\n   template-paper —— 胶片编辑风：褪色(近黑白)照片 + 胶片颗粒 + 半调网点（中性，不发黄）。\n   关键词用 iOS 文本选中（黄底 + 蓝手柄），右键菜单浮层紧贴选中上方。\n   ============================================================ */\n:root{\n  --paper-0:#ECEBE7;     /* 中性纸白（微暖、不黄） */\n  --paper-1:#D5D4CF;     /* 暗部 */\n  --ink:#1E1B16;         /* 深墨标题 */\n  --ink-soft:#56514A;\n  --sel:#FFD23F;         /* iOS 选中高亮黄 */\n  --grip:#2563EB;        /* iOS 选中手柄蓝 */\n  --font-zh:"PingFang SC","Source Han Sans SC","Noto Sans SC",sans-serif;\n  --font-en:"Archivo","Helvetica Neue",sans-serif;\n  --mono:"SF Mono","JetBrains Mono",monospace;\n}\n*{margin:0;padding:0;box-sizing:border-box}\nhtml,body{width:100%;height:100%;overflow:hidden;background:var(--paper-0)}\n.stage{position:relative;width:100%;height:100%;overflow:hidden;container-type:size;font-family:var(--font-zh)}\n\n/* z0 中性纸底 */\n.paper-base{position:absolute;inset:0;z-index:0;background:radial-gradient(120% 100% at 50% 32%,var(--paper-0),var(--paper-1));}\n/* z0 照片：褪色为近黑白（不加暖黄），multiply 融入 */\n.bg-photo{position:absolute;inset:0;z-index:0;width:100%;height:100%;object-fit:cover;\n  filter:saturate(.45) contrast(1.03) brightness(1.05);mix-blend-mode:multiply;opacity:.78;}\n.bg-grad{position:absolute;inset:0;z-index:0;background:var(--paper-1)}\n/* z1 半调网点（halftone screen）：经典印刷网纹 */\n.halftone{position:absolute;inset:-30%;z-index:1;mix-blend-mode:multiply;opacity:.07;\n  background-image:radial-gradient(circle,rgba(10,10,10,1) 0.5px,transparent 0.9px);\n  background-size:2.4px 2.4px;transform:rotate(15deg) scale(1.5);}\n/* z1 胶片颗粒（film grain）：细噪点，主纹理 */\n.film{position:absolute;inset:0;z-index:1;mix-blend-mode:overlay;opacity:.26;\n  background-image:url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'140\' height=\'140\'%3E%3Cfilter id=\'g\'%3E%3CfeTurbulence type=\'fractalNoise\' baseFrequency=\'1.1\' numOctaves=\'2\' stitchTiles=\'stitch\'/%3E%3CfeColorMatrix type=\'saturate\' values=\'0\'/%3E%3C/filter%3E%3Crect width=\'100%25\' height=\'100%25\' filter=\'url(%23g)\'/%3E%3C/svg%3E");}\n/* z1 幕布：文字侧提亮（中性）+ 中性暗角 */\n.bg-veil{position:absolute;inset:0;z-index:1;pointer-events:none;\n  background:radial-gradient(130% 100% at 50% 42%,transparent 56%,rgba(30,28,24,.26)),\n            linear-gradient(90deg,rgba(236,235,231,.72) 0%,rgba(236,235,231,.22) 40%,transparent 62%);}\n.person-left .bg-veil{background:radial-gradient(130% 100% at 50% 42%,transparent 56%,rgba(30,28,24,.26)),\n            linear-gradient(270deg,rgba(236,235,231,.72) 0%,rgba(236,235,231,.22) 40%,transparent 62%);}\n\n/* z2 文字 */\n.copy{position:absolute;z-index:2;display:flex;flex-direction:column;}\n.kicker{font-family:var(--mono);color:var(--ink-soft);letter-spacing:.18em;text-transform:uppercase;width:max-content;}\n.title{color:var(--ink);font-weight:700;line-height:1.18;letter-spacing:-.005em;display:flex;flex-direction:column;gap:.26em;}\n.title .tline{white-space:nowrap;width:max-content}\n/* iOS 文本选中：黄底 + 两端蓝手柄 */\n.title .hi{position:relative;background:var(--sel);padding:.06em .04em;border-radius:.02em;\n  box-decoration-break:clone;-webkit-box-decoration-break:clone;}\n.title .hi .grip{position:absolute;top:-.16em;bottom:-.16em;width:.06em;background:var(--grip)}\n.title .hi .grip.s{left:-.05em}.title .hi .grip.e{right:-.05em}\n.title .hi .grip::before{content:"";position:absolute;left:50%;transform:translateX(-50%);\n  width:.34em;height:.34em;border-radius:50%;background:var(--grip)}\n.title .hi .grip.s::before{top:-.28em}.title .hi .grip.e::before{bottom:-.28em}\n/* 右键菜单浮层：紧贴选中上方，向左展开（避开右侧人物），箭头朝下 */\n.title .hi .cmenu{position:absolute;left:-.05em;bottom:100%;margin-bottom:.55em;z-index:6;\n  display:flex;background:#2B2B2E;border-radius:.55em;box-shadow:0 14px 34px rgba(0,0,0,.4);\n  white-space:nowrap;font-weight:600;letter-spacing:0;-webkit-text-stroke:0;}\n.title .hi .cmenu .ci{display:flex;align-items:center;padding:.5em .8em;color:#F2F2F4;\n  border-right:1px solid rgba(255,255,255,.13)}\n.title .hi .cmenu .ci:last-child{border-right:0}\n.title .hi .cmenu::after{content:"";position:absolute;left:1.4em;top:100%;margin-top:-.42em;\n  width:.84em;height:.84em;background:#2B2B2E;transform:rotate(45deg)}\n/* 人物在左时镜像：高亮在右、菜单向左展开 */\n.person-left .title .hi .cmenu{left:auto;right:-.05em}\n.person-left .title .hi .cmenu::after{left:auto;right:1.4em}\n.subtitle{color:var(--ink-soft);font-weight:600;text-align:right;width:max-content}\n\n/* z5 人物：褪色近黑白，软投影脱离纸面（不跳出，做氛围） */\n.person{position:absolute;inset:0;z-index:5;width:100%;height:100%;object-fit:cover;\n  filter:saturate(.55) contrast(1.04) brightness(1.02) drop-shadow(0 16px 26px rgba(40,36,28,.4));}\n\n/* z7 品牌 + 落款 */\n.brand{position:absolute;z-index:7;left:4.5cqw;bottom:4.5cqh;color:var(--ink);font-weight:700;\n  letter-spacing:.14em;font-size:2.5cqh;opacity:.8}\n.person-left .brand{left:auto;right:4.5cqw}\n\n/* ---------- 多比例 ---------- */\n.ratio-16x9 .copy{left:5cqw;top:50%;transform:translateY(-50%);gap:2.4cqh;width:56cqw}\n.ratio-16x9 .kicker{font-size:2.1cqh}\n.ratio-16x9 .title{font-size:10.2cqh}\n.ratio-16x9 .cmenu{font-size:2.3cqh}\n.ratio-16x9 .subtitle{font-size:2.5cqh;right:5cqw;bottom:5cqh;position:absolute}\n\n.ratio-4x3 .copy{left:5cqw;top:48%;transform:translateY(-50%);gap:2.2cqh;width:48cqw}\n.ratio-4x3 .kicker{font-size:2.3cqh}\n.ratio-4x3 .title{font-size:8.2cqh}\n.ratio-4x3 .cmenu{font-size:2.4cqh}\n.ratio-4x3 .subtitle{font-size:2.6cqh;right:5cqw;bottom:5cqh;position:absolute}\n\n/* 3:4：标题压上方，照片在下；横图来源用下方照片带 */\n.src-wide.ratio-3x4 .bg-photo,.src-wide.ratio-3x4 .person{top:auto;bottom:0;height:74%}\n.ratio-3x4 .copy{left:6cqw;right:6cqw;top:13cqh;gap:2cqh;width:auto}\n.ratio-3x4 .kicker{font-size:2.8cqw}\n.ratio-3x4 .title{font-size:8.4cqw}\n.ratio-3x4 .cmenu{font-size:3cqw}\n.ratio-3x4 .subtitle{font-size:3cqw;right:6cqw;bottom:13cqh;position:absolute}\n.ratio-3x4 .brand{left:50%;transform:translateX(-50%)}\n\n.no-photo .bg-photo{display:none}\n</style>\n</head>\n<body class="{{BODY_CLASS}}">\n  <div class="stage">\n    <div class="paper-base"></div>\n    {{BGPHOTO_HTML}}\n    <div class="halftone"></div>\n    <div class="film"></div>\n    <div class="bg-veil"></div>\n    <div class="copy">\n      {{KICKER_HTML}}\n      <h1 class="title">{{TITLE_HTML}}</h1>\n    </div>\n    {{PERSON_HTML}}\n    {{SUBTITLE_HTML}}\n    <div class="brand">{{BRAND_NAME}}</div>\n  </div>\n</body>\n</html>\n'}
