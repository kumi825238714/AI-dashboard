"""Local media production. Work directories are owned by the caller's isolated Store."""
from . import operation_progress as progress
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import uuid
import zipfile
from copy import deepcopy
from pathlib import Path

from . import materials

MEDIA_TYPES = {".m4a": "audio/mp4", ".mp4": "video/mp4", ".zip": "application/zip", ".txt": "text/plain; charset=utf-8", ".srt": "text/plain; charset=utf-8"}


def root(store, project_id):
    if not isinstance(project_id, str) or not re.fullmatch(r"[a-f0-9]{32}", project_id):
        raise ValueError("项目 ID 无效")
    base = Path(store.path).parent / "fusion_artifacts"
    path = base / project_id
    if base.is_symlink() or path.is_symlink():
        raise ValueError("媒体目录不得是符号链接")
    return path


def safe_file(store, project_id, name):
    folder = root(store, project_id)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,180}\.(?:m4a|mp4|zip|txt|srt)", name):
        raise ValueError("媒体文件名无效")
    path = folder / name
    if path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve():
        raise LookupError("媒体不存在")
    return path


def url(project_id, name):
    return f"/api/fusion/media/{project_id}/{name}"


def run(args, *, timeout=180, capture=False):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              stderr=subprocess.PIPE, timeout=timeout, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("本机媒体处理失败，请检查 FFmpeg / 中文语音与磁盘空间") from exc


def ff(*args, capture=False):
    return run([materials.ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-threads", "1", *map(str, args)], capture=capture)


def duration_ms(path):
    # Decode to exact sample counts, independent of ffprobe availability and container rounding.
    pcm = ff("-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1", capture=True)
    return round(len(pcm) / 32)


def voices():
    if not Path("/usr/bin/say").is_file():
        return []
    try:
        output = run(["/usr/bin/say", "-v", "?"], timeout=10, capture=True).decode()
    except ValueError:
        return []
    found = [line.split("zh_")[0].strip() for line in output.splitlines() if "zh_" in line]
    return sorted(found, key=lambda v: (v not in ("Tingting", "Meijia", "Sinji"), v))


def synthesize(text, output, voice):
    source = output.with_suffix(".txt")
    source.write_text(text, encoding="utf-8")
    run(["/usr/bin/say", "-v", voice, "-f", str(source), "-o", str(output)], timeout=60)


def measure(project, script, directory, *, tts_runner=None, voice=None):
    progress.declare('fusion_tts', '中文逐镜语音测时', ['初始化中文语音测时', '逐镜 TTS 合成与毫秒测时', 'FFmpeg 拼接全片试听轨', '写回实测时长'])
    progress.advance(0, 10)
    selected = voices() if tts_runner is None else [voice or "injected"]
    if not selected or voice and voice not in selected:
        raise ValueError("未找到可用中文发音人，请在系统语音设置下载中文声音；人工编辑仍可使用")
    voice = voice or selected[0]
    ver, pid = script["version"], project["id"]
    shots, files = deepcopy(script["shots"]), []
    for i, shot in enumerate(shots):
        name = f"voice-v{ver}-s{i+1}.m4a"
        path = directory / name
        if shot["narration"]:
            raw = directory / f"voice-{i}.aiff"
            (tts_runner or synthesize)(shot["narration"], raw, voice)
            ff("-i", raw, "-ar", "44100", "-ac", "1", "-c:a", "aac", path)
            measured = duration_ms(path)
        else:
            measured = 0
            ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", (shot["end_ms"]-shot["start_ms"])/1000, "-c:a", "aac", path)
        shot["timing"].update(measured=True, method="local_tts", measured_ms=measured,
                              over_budget_ms=max(0, measured-shot["timing"]["budget_ms"]), voice=voice)
        shot["timing"]["audio_url"] = url(pid, name)
        files.append(path)
        progress.advance(1, 15+67*(i+1)/len(shots), unit_current=i+1, unit_total=len(shots), unit_label="镜语音测时")
    inputs, filters = [], []
    for i, (shot, path) in enumerate(zip(shots, files)):
        inputs += ["-i", path]
        filters.append(f"[{i}:a]adelay={shot['start_ms']}:all=1[a{i}]")
    length = max(project["duration_seconds"]*1000, *(s["start_ms"]+s["timing"]["measured_ms"] for s in shots)) / 1000
    filters.append("".join(f"[a{i}]" for i in range(len(shots)))+f"amix=inputs={len(shots)}:normalize=0,apad,atrim=duration={length}[out]")
    name = f"voiceover-v{ver}.m4a"
    progress.advance(2, 92)
    ff(*inputs, "-filter_complex", ";".join(filters), "-map", "[out]", "-c:a", "aac", directory/name)
    progress.advance(3, 100)
    return dict(shots=shots, audio_url=url(pid, name), audio_files=[p.name for p in files]+[name],
                timing_scope="本机中文 TTS 实测；超预算音轨保留完整发音，请缩字后重新测时", voice=voice)


def palette(project):
    ref = project.get("references", {}).get("style", {})
    colors = re.findall(r"#[0-9A-Fa-f]{6}\b", json.dumps(ref.get("extracted", {}), ensure_ascii=False))
    return (colors + ["#1E1B4B", "#4F46E5"])[:2]


SWIFT = r'''
import AppKit
import Foundation
let jobs = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))) as! [[String: Any]]
func color(_ s: String) -> NSColor {
 let n = Int(s.dropFirst(), radix: 16) ?? 1973067
 return NSColor(calibratedRed: CGFloat((n >> 16) & 255)/255, green: CGFloat((n >> 8) & 255)/255, blue: CGFloat(n & 255)/255, alpha: 1)
}
for j in jobs {
 let image = NSImage(size: NSSize(width: 540, height: 960))
 image.lockFocus()
 color(j["background"] as! String).setFill(); NSRect(x: 0, y: 0, width: 540, height: 960).fill()
 color(j["accent"] as! String).setFill(); NSBezierPath(roundedRect: NSRect(x: 28, y: 260, width: 484, height: 480), xRadius: 22, yRadius: 22).fill()
 func text(_ key: String, _ y: CGFloat, _ size: CGFloat, _ height: CGFloat) {
  let paragraph = NSMutableParagraphStyle(); paragraph.lineSpacing = 9; paragraph.lineBreakMode = .byCharWrapping
  let attrs: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: size, weight: .semibold), .foregroundColor: NSColor.white, .paragraphStyle: paragraph]
  (j[key] as! NSString).draw(in: NSRect(x: 52, y: y, width: 436, height: height), withAttributes: attrs)
 }
 text("title", 824, 24, 95); text("time", 770, 20, 45)
 text("role", 639, 38, 80); text("visual", 324, 28, 294)
 text("subtitle", 176, 36, 72); text("narration", 38, 26, 128)
 NSColor.white.setFill(); NSRect(x: 28, y: 750, width: 484 * (j["progress"] as! Double), height: 6).fill()
 image.unlockFocus()
 let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
 try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: j["path"] as! String))
}
'''


def geometric_card(path, colors, index, count):
    """Portable 24-bit BMP fallback; captions remain in the MP4 subtitle track."""
    w, h = 540, 960
    rgb = [tuple(bytes.fromhex(c[1:])) for c in colors]
    pixels = bytearray()
    # Seven segment mirror-free shot numeral.
    digits = ("abcedf", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgecd", "abc", "abcdefg", "abfgcd")
    rects = {"a": (210, 300, 100, 12), "b": (298, 310, 12, 95), "c": (298, 415, 12, 95), "d": (210, 505, 100, 12),
             "e": (210, 415, 12, 95), "f": (210, 310, 12, 95), "g": (210, 405, 100, 12)}
    for y in range(h-1, -1, -1):
        for x in range(w):
            color = rgb[1] if 28 < x < 512 and 220 < y < 700 else rgb[0]
            if 70 < y < 78 and 28 < x < 28+484*(index+1)/count:
                color = (255, 255, 255)
            for k in digits[(index+1) % 10]:
                a, b, c, d = rects[k]
                if a <= x < a+c and b <= y < b+d:
                    color = (255, 255, 255)
            pixels.extend(reversed(color))
    header = b"BM"+struct.pack("<IHHI", 54+len(pixels), 0, 0, 54)+struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    path.write_bytes(header+pixels)


def cards(project, shots, directory):
    export = progress.current_kind() == "fusion_export"
    def report_card(index, total):
        progress.advance(0 if export else 1, (30 if export else 25)+(30 if export else 47)*index/total, unit_current=index, unit_total=total, unit_label="镜画面卡")
    colors, jobs = palette(project), []
    for i, s in enumerate(shots):
        visual=s["visual"]
        for setting in project.get("continuity",{}).values():
            visual=visual.replace(setting,"")
        visual=visual.strip("。；; \n")+"\n"+s["action"]
        jobs.append(dict(title=project["title"][:45], time=f"镜头 {i+1:02d} / {len(shots):02d}   {s['start_ms']/1000:g}–{s['end_ms']/1000:g} s",
                         role=s["role"][:35], visual=visual[:124]+("…" if len(visual)>124 else ""), subtitle=s["subtitle"][:22], narration=s["narration"][:70],
                         background=colors[0], accent=colors[1], progress=(i+1)/len(shots), path=str(directory/f"card-{i+1}.png")))
    if shutil.which("swift") and os.uname().sysname == "Darwin":
        script, source = directory/"cards.swift", directory/"cards.json"
        script.write_text(SWIFT, encoding="utf-8")
        try:
            for index, job in enumerate(jobs):
                source.write_text(json.dumps([job], ensure_ascii=False), encoding="utf-8")
                run([shutil.which("swift"), str(script), str(source)], timeout=120)
                report_card(index+1, len(jobs))
            return [Path(j["path"]) for j in jobs], "coretext_chinese"
        except ValueError:
            pass
    paths = []
    for i in range(len(shots)):
        path = directory/f"card-{i+1}.bmp"
        geometric_card(path, colors, i, len(shots))
        paths.append(path)
        report_card(i+1, len(shots))
    return paths, "geometric_fallback_with_soft_subtitles"


def timestamp(ms):
    s, milli = divmod(ms, 1000)
    m, sec = divmod(s, 60)
    h, minute = divmod(m, 60)
    return f"{h:02d}:{minute:02d}:{sec:02d},{milli:03d}"


def srt(shots):
    return "\n\n".join(f"{i+1}\n{timestamp(s['start_ms'])} --> {timestamp(s['end_ms'])}\n{s['narration'] or s['subtitle'] or s['role']}" for i, s in enumerate(shots))+"\n"


def render_animatic(store, project, board, script, directory):
    progress.declare('fusion_animatic', '生成有声动态样片', ['准备口播音轨', '逐镜绘制分镜画面卡', 'FFmpeg 合成 H.264/AAC 有声动态样片'])
    progress.advance(0, 15)
    shots = board["shots"]
    images, renderer = cards(project, shots, directory)
    parts = []
    for i, (shot, card) in enumerate(zip(shots, images)):
        path = directory/f"part-{i}.mp4"
        seconds = (shot["end_ms"]-shot["start_ms"])/1000
        ff("-loop", "1", "-framerate", "24", "-i", card, "-t", seconds,
           "-vf", "zoompan=z='min(zoom+0.00015,1.025)':d=1:s=540x960:fps=24,format=yuv420p", "-an", "-c:v", "libx264", "-preset", "veryfast", path)
        parts.append(path)
    listing = directory/"parts.txt"
    listing.write_text("\n".join("file '"+p.name+"'" for p in parts), encoding="utf-8")
    subtitle = directory/"subtitles.srt"
    subtitle.write_text(srt(shots), encoding="utf-8")
    audio = existing_audio(store, project, script)
    args = ["-f", "concat", "-safe", "1", "-i", listing]
    args += ["-i", audio] if audio else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    name = f"animatic-v{board['version']}.mp4"
    progress.advance(2, 92)
    ff(*args, "-i", subtitle, "-map", "0:v:0", "-map", "1:a:0", "-map", "2:s:0", "-t", project["duration_seconds"],
       "-c:v", "copy", "-c:a", "aac", "-c:s", "mov_text", "-movflags", "+faststart", directory/name)
    return dict(name=name, url=url(project["id"], name), renderer=renderer, has_tts=bool(audio),
                script_version=script["version"], storyboard_version=board["version"], scope="动态分镜卡预演，非生成实拍成片；实测超时配音按全片时长裁切")


def existing_audio(store, project, script):
    name = script.get("audio_url", "").rsplit("/", 1)[-1]
    try:
        return safe_file(store, project["id"], name) if name else None
    except (ValueError, LookupError):
        return None


def seedance(project, shots):
    continuity = project["continuity"]
    colors = palette(project)
    base = "第一层：基础设定逐字锁定\n" + "\n".join(f"{k}：{v}" for k, v in continuity.items())
    base += "\n固定教具：自制对照卡与自有演示台。@图片1 为待上传的自有角色锚点；@图片2 为待上传的自有场景锚点；上传核验后才可引用。"
    light = f"第二层：光影三层结构\n光源层：{continuity['lighting']}；光行为层：柔光包裹人物，教具阴影方向不变；色调层：主色 {colors[0]}，辅助色 {colors[1]}，保持白平衡与肤色。"
    def directed(subset, origin):
        events = [f"[{(max(s['start_ms'],origin)-origin)/1000:.3f}–{(s['end_ms']-origin)/1000:.3f}s] {s['role']}；画面：{s['visual']}；动作：{s['action']}；运镜/卡点：{s['transition']}；花字：{s['subtitle']}" for s in subset]
        sound = "第四层：环境与口播声音策略\n保持同一讲师自然中文音色；低环境声避让人声；不生成未授权音乐。\n"+"\n".join(f"{s['shot_id']}：{s['narration']}；{s['sound']}" for s in subset)
        return "\n\n".join([base, light, "第三层：时间戳动作与运镜轨迹\n"+"\n".join(events), sound])
    total = project["duration_seconds"]*1000
    count = math.ceil(total/15000)
    edges = [round(i*total/count) for i in range(count+1)]
    segments = []
    for i, (start, end) in enumerate(zip(edges, edges[1:])):
        sub = [dict(s, start_ms=max(start, s["start_ms"]), end_ms=min(end, s["end_ms"])) for s in shots if s["start_ms"] < end and s["end_ms"] > start]
        segments.append(dict(index=i, start_ms=start, end_ms=end, duration_seconds=(end-start)/1000,
                             prompt=directed(sub, start), continuity=continuity,
                             handoff="接前段实际尾帧；跨段台词以剪辑配音对齐，禁止重复整句" if i else "上传并核验自有角色和场景锚点"))
    return dict(status="prompt_draft", submitted=False, continuity=continuity, segments=segments,
                shot_prompts=[dict(shot_id=s["shot_id"], start_ms=s["start_ms"], end_ms=s["end_ms"], prompt=directed([s], s["start_ms"])) for s in shots],
                note="Seedance 2.0 每段 ≤15 秒；本包只交付导演提示词，锚点待上传，未提交付费生成。")


def build_jianying_bundle(store, project, board, script, directory):
    progress.declare('fusion_export', '导出剪映草稿包', ['准备分镜图卡与音频素材', '编译时间轴草稿与安全安装脚本', '打包 ZIP 归档'])
    progress.advance(0, 30)
    images, renderer = cards(project, board["shots"], directory)
    progress.advance(1, 72)
    uid = lambda: str(uuid.uuid4()).upper()
    videos, texts, audios, tracks = [], [], [], []
    video_segments, narration_segments, overlay_segments, audio_segments = [], [], [], []
    def segment(material_id, start, length, kind, order):
        return dict(id=uid(), material_id=material_id, target_timerange=dict(start=start, duration=length),
                    source_timerange=dict(start=0, duration=length) if kind != "text" else None,
                    speed=1.0, volume=1.0, visible=True, track_attribute=0, track_render_index=order,
                    render_index=order, reverse=False, extra_material_refs=[], uniform_scale=dict(on=True, value=1),
                    clip=dict(alpha=1, rotation=0, scale=dict(x=1,y=1), transform=dict(x=0,y=-0.65 if order==2 else 0), flip=dict(horizontal=False,vertical=False)))
    for i, (s, card) in enumerate(zip(board["shots"], images)):
        start, length = s["start_ms"]*1000, (s["end_ms"]-s["start_ms"])*1000
        ident = uid()
        videos.append(dict(id=ident, type="photo", path="assets/images/"+card.name, material_name=card.name, width=540, height=960,
                           duration=length, crop=dict(upper_left_x=0,upper_left_y=0,upper_right_x=1,upper_right_y=0,lower_left_x=0,lower_left_y=1,lower_right_x=1,lower_right_y=1), crop_ratio="free", crop_scale=1))
        video_segments.append(segment(ident, start, length, "video", 0))
        for order, value, dest in ((1,s["narration"],narration_segments),(2,s["subtitle"],overlay_segments)):
            if not value:
                continue
            tid = uid()
            content = json.dumps(dict(text=value, styles=[dict(range=[0,len(value)], size=8, fill=dict(content=dict(solid=dict(color=[1,1,1]))))]), ensure_ascii=False)
            texts.append(dict(id=tid, type="text", content=content, font_size=8, text_color="#FFFFFF", alignment=1, line_spacing=0.02, letter_spacing=0, font_path="", font_id="", check_flag=7, global_alpha=1))
            dest.append(segment(tid, start, length, "text", order))
    audio = existing_audio(store, project, script)
    if audio:
        ident = uid()
        audios.append(dict(id=ident, type="extract_music", path="assets/audio/"+audio.name, name=audio.name, duration=project["duration_seconds"]*1000000, volume=1))
        audio_segments.append(segment(ident, 0, project["duration_seconds"]*1000000, "audio", 3))
    for name, kind, segs in (("主视频占位卡（替换自有素材）","video",video_segments),("独立口播字幕","text",narration_segments),("花字高亮","text",overlay_segments),("TTS 参考配音","audio",audio_segments)):
        tracks.append(dict(id=uid(), type=kind, name=name, attribute=0, flag=0, segments=segs))
    draft = dict(id=uid(), name=project["title"], version=360000, new_version="110.0.0", duration=project["duration_seconds"]*1000000, fps=30,
                 canvas_config=dict(width=1080,height=1920,ratio="9:16"), color_space=0, config=dict(maintrack_adsorb=True),
                 materials=dict(videos=videos,texts=texts,audios=audios,material_animations=[],speeds=[],canvases=[],sound_channel_mappings=[]), tracks=tracks,
                 platform=dict(app_id=3704,app_version="5.9.0",os="mac",os_version=""))
    # Empty collections are required by several desktop draft readers, even when
    # this project uses no effect. Keep schema defaults, not embedded vendor code.
    for key in ("ai_translates","audio_balances","audio_effects","audio_fades","audio_track_indexes","beats","chromas",
                "color_curves","digital_humans","drafts","effects","flowers","green_screens","handwrites","hsl","images",
                "log_color_wheels","loudnesses","manual_deformations","masks","material_colors","multi_language_refs",
                "placeholders","plugin_effects","primary_color_wheels","realtime_denoises","shapes","smart_crops","smart_relights",
                "stickers","tail_leaders","text_templates","time_marks","transitions","video_effects","video_trackings","vocal_beautifys","vocal_separations"):
        draft["materials"].setdefault(key,[])
    draft.update(source="default",cover=None,create_time=0,update_time=0,extra_info=None,relationships=[],keyframe_graph_list=[],
                 keyframes={key:[] for key in ("adjusts","audios","effects","filters","handwrites","stickers","texts","videos")},
                 last_modified_platform=dict(draft["platform"]),free_render_index_mode_on=False,render_index_track_mode_on=False,
                 group_container=None,mutable_config=None,retouch_cover=None,static_cover_image_path="",time_marks=None)
    meta = dict(draft_id=draft["id"], draft_name=project["title"], draft_fold_path="", draft_root_path="", draft_cover="", draft_content="draft_content.json",
                tm_duration=draft["duration"], tm_draft_create=0, tm_draft_modified=0, draft_materials=[dict(type=k,value=[]) for k in (0,1,2,3,6,7,8)], draft_type="", draft_is_invisible=False)
    name = f"jianying-{project['id']}-v{board['version']}.zip"
    checklist = "\n".join([project["title"], "先完整解压本包。在剪映中新建一个空白草稿并返回首页，找到该空白草稿目录。不要覆盖已有作品。",
        '运行 python3 install_draft.py --draft-folder "空白草稿完整路径" 查看检查结果；确认后添加 --apply。脚本拒绝覆盖非空草稿，自动备份 JSON、复制素材并重连绝对路径。',
        "本包同时提供 draft_content.json 与 macOS 剪映 11.8 使用的 draft_info.json；仅复制 ZIP 或文件夹不等于完成本地草稿登记。安装到剪映已创建的空白草稿后，从首页重新打开。",
        "本包是多轨道可编辑草稿候选；尚未在你的剪映版本完成导入验收。占位图需替换为自有拍摄/录屏。字幕也可单独拖入 subtitles.srt。",
        "预览后核对中文字体、画幅、字幕、安全区和配音。没有 TTS 时音频轨为空，请自行录音。",
        *[f"{s['shot_id']} {s['start_ms']}–{s['end_ms']}ms | {s['visual']} | {s['action']} | {s['material_source']}" for s in board["shots"]]])
    progress.advance(2, 95, "打包 ZIP 归档")
    with zipfile.ZipFile(directory/name, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, body in (("draft_content.json", draft),("draft_info.json", draft),("draft_meta_info.json",meta)):
            archive.writestr(filename,json.dumps(body,ensure_ascii=False,indent=2))
        archive.writestr("install_draft.py", JIANYING_INSTALLER)
        archive.writestr("subtitles.srt",srt(board["shots"]))
        archive.writestr("shooting_and_edit_checklist.txt",checklist)
        for card in images:
            archive.write(card,"assets/images/"+card.name)
        if audio:
            for filename in script.get("audio_files", [audio.name]):
                path = safe_file(store, project["id"], filename)
                archive.write(path,"assets/audio/"+path.name)
    return dict(name=name,url=url(project["id"],name),renderer=renderer,import_verified=False,
                script_version=script["version"],storyboard_version=board["version"],note="草稿结构与素材已打包；剪映客户端导入尚待验收，不是可直接导入 ZIP 的承诺")


# Included in each ZIP so relocation works without access to the dashboard repo.
# Requires a native, empty draft: no global draft index or existing work is replaced.
JIANYING_INSTALLER = r'''"""Install into a closed, empty draft created by Jianying; dry-run by default."""
import argparse
import json
import os
import shutil
import uuid
import zipfile
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft-folder", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    target = Path(args.draft_folder).expanduser()
    if target.is_symlink() or not target.is_dir() or target.resolve() == source:
        raise ValueError("目标必须是剪映创建的独立空白草稿目录")
    target = target.resolve()
    meta_file = target / "draft_meta_info.json"
    files = [target / name for name in ("draft_content.json", "draft_info.json") if (target / name).exists()]
    if not meta_file.is_file() or not files or any(p.is_symlink() for p in [meta_file, *files]):
        raise ValueError("缺少剪映原生草稿文件，或文件是符号链接")
    for path in files:
        native = json.loads(path.read_text(encoding="utf-8"))
        if native.get("duration", 0) or any(t.get("segments") for t in native.get("tracks", [])):
            raise ValueError("拒绝覆盖非空草稿，请新建空白草稿并返回首页")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    if not meta.get("draft_id"):
        raise ValueError("缺少原生草稿 ID")
    draft = json.loads((source / "draft_content.json").read_text(encoding="utf-8"))
    assets = source / "assets"
    if not assets.is_dir() or assets.is_symlink() or (target / "assets").exists() or (target / "assets").is_symlink():
        raise ValueError("缺少素材目录，或目标已有素材；请使用新的空白草稿")
    subtitle = source / "subtitles.srt"
    destination_subtitle = target / "subtitles.srt"
    if not subtitle.is_file() or subtitle.is_symlink() or destination_subtitle.exists() or destination_subtitle.is_symlink():
        raise ValueError("字幕文件缺失、为符号链接或目标已有字幕；请使用新的空白草稿")
    for path in assets.rglob("*"):
        if path.is_symlink():
            raise ValueError("素材不能是符号链接")
    for kind in ("videos", "audios"):
        for material in draft["materials"].get(kind, []):
            relative = Path(material["path"])
            if relative.is_absolute() or ".." in relative.parts or not relative.parts or relative.parts[0] != "assets":
                raise ValueError("素材路径超出包目录")
            if not (source / relative).is_file():
                raise ValueError("素材缺失：" + str(relative))
            material["path"] = str(target / relative)
    meta.update(tm_duration=draft["duration"], draft_fold_path=str(target), draft_root_path=str(target.parent))
    print(json.dumps(dict(target=str(target), duration_us=draft["duration"], tracks=len(draft["tracks"]), apply=args.apply), ensure_ascii=False))
    if not args.apply:
        print("检查通过。请确保已退出此空白工程到剪映首页，再添加 --apply。")
        return
    backup = target / ("fusion-empty-backup-" + uuid.uuid4().hex + ".zip")
    with zipfile.ZipFile(backup, "x", zipfile.ZIP_DEFLATED) as archive:
        for path in [meta_file, *files]:
            archive.write(path, path.name)
    shutil.copytree(assets, target / "assets")
    shutil.copy2(subtitle, destination_subtitle)
    for name, data in (("draft_content.json", draft), ("draft_info.json", draft), ("draft_meta_info.json", meta)):
        staged = target / (".fusion-" + uuid.uuid4().hex + ".tmp")
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(staged, target / name)
    print("安装完成；保留原生草稿 ID 与登记。请在剪映首页重新打开，核对字幕、配音及画面。备份：" + str(backup))

if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        raise SystemExit(str(error))
'''


def build_hypit_bundle(project, board, script, directory):
    progress.declare('fusion_export', '导出 Hypit 工程包', ['准备分镜图卡与音频素材', '编译时间轴草稿与安全安装脚本', '打包 ZIP 归档'])
    progress.advance(0, 30)
    shots = board["shots"]
    progress.advance(1, 72)
    documents = {
        "Brief.md": f"# {project['title']}\n\n受众：{project['target_audience']}\n时长：{project['duration_seconds']} 秒，9:16。\n目标：{project['business_goal']}\n原创场景：{project['idea']}\n\n本包是 Hypit 导演交接资料，尚未编写 SVML/Recipe/Run 或提交 Runtime Build；无新增付费授权。\n",
        "Treatment.md": "# 导演处理\n\n"+"\n".join(f"{k}：{v}" for k,v in project["continuity"].items())+"\n\n"+"\n".join(f"{s['shot_id']}：{s['visual']}；{s['action']}；{s['transition']}" for s in shots),
        "Timeline.md": "# 有限时间轴\n\n"+"\n".join(f"- {s['start_ms']/1000:g}–{s['end_ms']/1000:g}s：shot-{i+1}；语义事件 reveal-{i+1}：{s['subtitle'] or s['role']}；{s['sound']}" for i,s in enumerate(shots)),
        "script.md": "# 口播与语义锚点\n\n这些锚点是交接标注，需在 Hypit Script 中编译为 Selections / Moments，不能当作已经测得的词级对齐。\n\n"+"\n\n".join(f"## shot-{i+1}\n\n[reveal-{i+1}] {s['narration']}\n\n画面响应：{s['subtitle'] or s['role']}" for i,s in enumerate(shots)),
        "package.json": json.dumps(dict(name="fusion-hypit-"+project["id"],version="0.0.0",private=True,type="module",hypit=dict(project=True))),
        "seedance-prompts.json": json.dumps(seedance(project,shots),ensure_ascii=False,indent=2),
        "subtitles.srt": srt(shots),
    }
    name = f"hypit-{project['id']}-v{board['version']}.zip"
    progress.advance(2, 95, "打包 ZIP 归档")
    with zipfile.ZipFile(directory/name,"w",zipfile.ZIP_DEFLATED) as archive:
        for filename, text in documents.items():
            archive.writestr(filename,text)
    return dict(name=name,url=url(project["id"],name),script_version=script["version"],storyboard_version=board["version"],
                scope="Hypit 导演交接包；待 /hypit 编写 Source、Recipe、Run 并渲染")


def workspace(store, project_id):
    folder = root(store, project_id)
    folder.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix=".build-", dir=folder)


def publish(directory, destination):
    """Only final safe files become addressable; incomplete intermediates stay private."""
    for path in directory.iterdir():
        if re.fullmatch(r"(?:voice(?:over|-v).*\.m4a|animatic-v\d+\.mp4|(?:jianying|hypit)-[a-f0-9]+-v\d+\.zip)", path.name):
            os.replace(path, destination/path.name)
