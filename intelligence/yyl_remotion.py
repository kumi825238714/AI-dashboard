"""Editable 16:9 Remotion projects plus deterministic local silent previews."""
from . import operation_progress as progress
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
import zipfile

from . import materials, yyl_thumbnail
from .yyl_teardown import skill_root

SKILL = skill_root('yyl-remotion-video')
THEMES = {
    "command-film": {"id": "command-film", "name": "Command Film", "nameZh": "暗黑命令室", "preview": {"shell": "#07090d", "surface": "#11151c", "text": "#eef3f8", "accent": "#ffb454"}},
    "studio-white": {"id": "studio-white", "name": "Studio White", "nameZh": "纯白教培室", "preview": {"shell": "#e9edf2", "surface": "#fbfcfe", "text": "#101318", "accent": "#1769ff"}},
    "research-desk": {"id": "research-desk", "name": "Research Desk", "nameZh": "研报分析台", "preview": {"shell": "#dfe3dc", "surface": "#f6f7f1", "text": "#182026", "accent": "#b46a1f"}},
}
LAYOUTS = ("chapter-explainer", "luxury-perspective-gallery", "comparison-split", "charity-doodle-poster")


def theme(name):
    if name not in THEMES:
        raise ValueError("请选择三套内置主题之一")
    path = SKILL / "themes" / name / "theme.json"
    if path.is_file():
        found = json.loads(path.read_text())
        if all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(found.get("preview", {}).get(k, ""))) for k in ("shell", "surface", "text", "accent")):
            return found
    return THEMES[name]


def plan(params):
    script = str(params.get("script", "")).strip()
    if not script or len(script) > 12000:
        raise ValueError("请提供 1–12000 字的讲解文案，不能只留一个选题")
    strength = params.get("strength", "Quick" if len(script) <= 450 else "Standard")
    if strength not in ("Quick", "Standard", "Strict"):
        raise ValueError("执行强度需要是 Quick、Standard 或 Strict")
    layout = params.get("layout", "chapter-explainer")
    if layout not in LAYOUTS:
        raise ValueError("动态片段布局无效")
    chunks = []
    for paragraph in re.split(r"\n+|(?<=[。！？!?；;])", script):
        if paragraph.strip():
            # Long sentences are divided to keep every screen legible.
            chunks.extend(paragraph.strip()[i:i+90] for i in range(0, len(paragraph.strip()), 90))
    frames = [max(60, len(text) * 7 + 24) for text in chunks]
    duration = sum(frames) / 30
    if strength == "Quick" and duration > 60:
        raise ValueError("文案预计超过 60 秒，请改用 Standard 或缩短文案")
    if strength == "Standard" and duration > 240:
        raise ValueError("文案预计超过 4 分钟，请改用 Strict")
    return {"script": script, "title": str(params.get("title", "动态讲解"))[:80], "strength": strength,
            "execution_strength_line": f"I will use {strength} because the supplied script has {len(script)} characters, an estimated {duration:.2f}s duration, and a 16:9 silent explainer target.",
            "layout": layout, "theme": theme(params.get("theme", "studio-white")),
            "chapters": chunks, "frames": frames, "total_frames": sum(frames), "duration_seconds": duration}


CHAPTER = r'''import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {narrations, settings} from './narrations';
import {timings} from './timing';
export const Chapter: React.FC<{index:number}> = ({index}) => {
 const frame=useCurrentFrame(),{fps}=useVideoConfig(),p=settings.theme.preview;
 const entrance=spring({frame,fps,config:{damping:24,stiffness:90}});
 const opacity=interpolate(frame,[0,12],[0,1],{extrapolateRight:'clamp'});
 const progress=interpolate(frame,[0,timings[index].durationFrames],[0,1],{extrapolateRight:'clamp'});
 const gallery=settings.layout==='luxury-perspective-gallery', split=settings.layout==='comparison-split';
 const items=gallery?[narrations[Math.max(0,index-1)],narrations[index],narrations[Math.min(narrations.length-1,index+1)]]:split?[narrations[Math.max(0,index-1)],narrations[index]]:[narrations[index]];
 return <AbsoluteFill style={{background:p.shell,color:p.text,fontFamily:'PingFang SC, sans-serif',padding:100}}>
  <div style={{fontSize:30,letterSpacing:4,color:p.accent}}>16:9 · {settings.theme.nameZh} · {String(index+1).padStart(2,'0')}</div>
  <h1 style={{fontSize:78,margin:'35px 0 48px',maxWidth:1650}}>{settings.title}</h1>
  <div style={{display:'flex',gap:32,perspective:1600,flex:1,alignItems:'center'}}>
   {items.map((text,i)=><div key={i} style={{background:p.surface,border:`2px solid ${p.accent}`,borderRadius:26,padding:48,flex:1,minHeight:380,opacity:opacity*(gallery&&i!==1?.45:1),
    transform:`translateY(${(1-entrance)*55+(gallery&&i!==1?25:0)}px) scale(${gallery?(i===1?1.06:.83)*(.88+.12*entrance):1}) rotateY(${gallery?(i-1)*-16:0}deg)`,boxShadow:gallery?'0 35px 90px #0005':undefined,zIndex:gallery&&i===1?2:1,margin:gallery?'0 -32px':0}}>
    <div style={{color:p.accent,fontSize:30,marginBottom:24}}>{split?(i===0?'前一要点':'当前要点'):'关键讲解'}</div>
    <div style={{fontSize:gallery?34:split?44:58,lineHeight:1.55,whiteSpace:'pre-wrap'}}>{text}</div>
   </div>)}
  </div>
  <div style={{display:'flex',gap:12,marginTop:35}}>{narrations.map((_,i)=><div key={i} style={{height:9,flex:1,background:p.accent,opacity:i<=index?1:.16}}/>)}</div>
  <div style={{height:4,marginTop:8,background:p.accent,width:`${progress*100}%`}}/>
  <div style={{fontSize:24,marginTop:20,opacity:.65}}>章节 {index+1} / {narrations.length} · 配音与字幕在后期加入</div>
 </AbsoluteFill>;
};
'''


def write_project(folder, info):
    folder = Path(folder)
    chapter = folder / "remotion/src/chapters/01-main"
    chapter.mkdir(parents=True, exist_ok=True)
    for name in ("public/assets", "preview-stills", "out"):
        (folder / "remotion" / name).mkdir(parents=True, exist_ok=True)
    (folder / "preview-stills").mkdir(exist_ok=True)
    for name in ("article.md", "script.md"):
        (folder / name).write_text(info["script"], encoding="utf-8")
    (folder / "outline.md").write_text('# ' + info["title"] + '\n\n' + '\n\n'.join(f'## {i+1}. 讲解要点\n\n{text}\n\n预计 {frames/30:.1f} 秒；以信息卡和章节进度显示。' for i, (text, frames) in enumerate(zip(info["chapters"], info["frames"]))), encoding="utf-8")
    package = {"name": "yyl-explainer", "private": True, "version": "1.0.0", "scripts": {"studio": "remotion studio src/index.ts", "lint": "tsc --noEmit", "render": "remotion render src/index.ts Explainer out/explainer-16x9.mp4"},
               "dependencies": {"@remotion/cli": "4.0.409", "remotion": "4.0.409", "react": "19.1.0", "react-dom": "19.1.0"},
               "devDependencies": {"typescript": "5.8.3", "@types/react": "19.1.0", "@types/react-dom": "19.1.0"}}
    (folder / "remotion/package.json").write_text(json.dumps(package, indent=2))
    (folder / "remotion/tsconfig.json").write_text(json.dumps({"compilerOptions": {"target": "ES2020", "lib": ["ES2020", "DOM"], "jsx": "react-jsx", "module": "ESNext", "moduleResolution": "Bundler", "strict": True, "esModuleInterop": True, "skipLibCheck": True, "noEmit": True}, "include": ["src"]}, indent=2))
    (folder / "remotion/src/index.ts").write_text("import {registerRoot} from 'remotion';\nimport {Root} from './Root';\nimport './tokens.css';\nregisterRoot(Root);\n")
    (folder / "remotion/src/Root.tsx").write_text("import React from 'react';\nimport {Composition} from 'remotion';\nimport {Explainer} from './Composition';\nexport const Root = () => <Composition id=\"Explainer\" component={Explainer} width={1920} height={1080} fps={30} durationInFrames={" + str(info["total_frames"]) + "}/>;\n")
    (folder / "remotion/src/Composition.tsx").write_text("import React from 'react';\nimport {Sequence} from 'remotion';\nimport {Chapter} from './chapters/01-main/Chapter';\nimport {timings} from './chapters/01-main/timing';\nexport const Explainer=()=> <>{timings.map((t,i)=><Sequence key={i} from={t.from} durationInFrames={t.durationFrames}><Chapter index={i}/></Sequence>)}</>;\n")
    (chapter / "Chapter.tsx").write_text(CHAPTER)
    (chapter / "narrations.ts").write_text("export const narrations = " + json.dumps(info["chapters"], ensure_ascii=False) + ";\nexport const settings = " + json.dumps({k: info[k] for k in ("title", "layout", "theme")}, ensure_ascii=False) + ";\n")
    offset, timing = 0, []
    for i, frames in enumerate(info["frames"]):
        timing.append({"step": i, "from": offset, "durationFrames": frames})
        offset += frames
    (chapter / "timing.ts").write_text("export const timings = " + json.dumps(timing) + ";\n")
    tokens = SKILL / 'themes' / info['theme']['id'] / 'tokens.css'
    (folder / 'remotion/src/tokens.css').write_text(tokens.read_text() if tokens.is_file() else ':root{}\n')
    (folder / 'remotion/src/theme.json').write_text(json.dumps(info['theme'], ensure_ascii=False, indent=2))
    template_dir = SKILL / 'templates' / info['layout']
    if template_dir.is_dir():
        target = folder / 'remotion/src/templates' / info['layout']
        target.mkdir(parents=True, exist_ok=True)
        for template in template_dir.glob('*.tsx'):
            shutil.copyfile(template, target / template.name)
    if info['layout'] == 'charity-doodle-poster' and template_dir.is_dir():
        (chapter / 'Chapter.tsx').write_text("import React from 'react';\nimport {CharityDoodlePoster} from '../../templates/charity-doodle-poster/CharityDoodlePoster';\nimport {narrations, settings} from './narrations';\nexport const Chapter: React.FC<{index:number}> = ({index}) => <CharityDoodlePoster headline={settings.title} body={narrations[index]}/>;\n")
    # Root snippets are usage examples, not executable modules in this project.
    tsconfig = folder / 'remotion/tsconfig.json'
    settings = json.loads(tsconfig.read_text())
    settings['exclude'] = ['src/templates/**/Root.snippet.tsx']
    tsconfig.write_text(json.dumps(settings, indent=2))


def still_html(info, index):
    p, text = info["theme"]["preview"], html.escape(info["chapters"][index])
    split = info["layout"] == "comparison-split"
    content = f'<article><small>关键讲解</small><p>{text}</p></article>'
    if split:
        content = f'<article><small>前一要点</small><p>{html.escape(info["chapters"][max(0,index-1)])}</p></article><article><small>当前要点</small><p>{text}</p></article>'
    if info['layout'] == 'luxury-perspective-gallery':
        content = ''.join(f'<article><small>讲解卡片</small><p>{html.escape(info["chapters"][i])}</p></article>' for i in (max(0,index-1),index,min(len(info['chapters'])-1,index+1)))
    bars = ''.join('<i class="done"></i>' if i <= index else '<i></i>' for i in range(len(info["chapters"])))
    return f'''<!doctype html><html lang="zh"><meta charset="utf-8"><style>
*{{box-sizing:border-box}}body{{margin:0;width:1920px;height:1080px;background:{p['shell']};color:{p['text']};font-family:"PingFang SC",sans-serif;padding:100px;overflow:hidden}}header{{font-size:30px;letter-spacing:4px;color:{p['accent']}}}h1{{font-size:78px;line-height:1.2;margin:35px 0 48px;max-height:188px;overflow:hidden}}main{{display:flex;gap:32px;align-items:center;min-height:480px;perspective:1600px}}article{{flex:1;min-width:0;min-height:380px;background:{p['surface']};border:2px solid {p['accent']};border-radius:26px;padding:48px}}small{{font-size:30px;color:{p['accent']}}}p{{font-size:{44 if split else 58}px;line-height:1.55;margin:24px 0 0;overflow-wrap:anywhere}}footer{{display:flex;gap:12px;margin-top:35px}}i{{height:9px;flex:1;background:{p['accent']};opacity:.16}}i.done{{opacity:1}}aside{{font-size:24px;opacity:.65;margin-top:25px}}.luxury-perspective-gallery article{{transform:rotateY(-4deg);box-shadow:0 35px 90px #0005}}.luxury-perspective-gallery main{{padding:0 75px}}
.luxury-perspective-gallery article{{margin:0 -32px;transform:scale(.83) rotateY(16deg);opacity:.45}}.luxury-perspective-gallery article:nth-child(2){{transform:scale(1.06);opacity:1;z-index:2}}.luxury-perspective-gallery article:last-child{{transform:scale(.83) rotateY(-16deg)}}.luxury-perspective-gallery p{{font-size:34px}}
</style><body class="{info['layout']}"><header>16:9 · {html.escape(info['theme']['nameZh'])} · {index+1:02d}</header><h1>{html.escape(info['title'])}</h1><main>{content}</main><footer>{bars}</footer><aside>章节 {index+1} / {len(info['chapters'])} · 配音与字幕在后期加入</aside></body></html>'''


def render_video(folder, info):
    """Encode frame-timed chapter motion with a slow push and smooth fades."""
    folder = Path(folder)
    clips = []
    for index, frames in enumerate(info["frames"]):
        image = folder / "preview-stills" / f"still-{index+1:02d}.png"
        clip = folder / f"chapter-{index+1:02d}.mp4"
        # 1.5% push-in leaves the 100px text safe area intact. Each chapter is exact frames.
        filters = f"zoompan=z='1+0.015*on/{frames}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={frames}:s=1920x1080:fps=30,fade=t=in:st=0:d=0.2,fade=t=out:st={max(0,frames/30-.2):.5f}:d=0.2,format=yuv420p"
        command = [materials.ffmpeg(), "-nostdin", "-v", "error", "-y", "-threads", "2", "-i", str(image),
                   "-vf", filters, "-filter_threads", "1", "-frames:v", str(frames), "-an", "-c:v", "libx264",
                   "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", str(clip)]
        subprocess.run(command, capture_output=True, timeout=180, check=True)
        clips.append(clip)
        progress.advance(2, 70+22*(index+1)/len(info["frames"]), unit_current=index+1, unit_total=len(info["frames"]), unit_label="章动态片段")
    listing = folder / ".concat.txt"
    listing.write_text(''.join("file '" + clip.name + "'\n" for clip in clips))
    target = folder / "explainer-16x9.mp4"
    subprocess.run([materials.ffmpeg(), "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "1", "-i", str(listing),
                    "-an", "-c", "copy", "-movflags", "+faststart", str(target)], capture_output=True, timeout=60, check=True)
    for clip in clips:
        clip.unlink()
    listing.unlink()


def generate(directory, params, *, mode="stills", renderer=None):
    progress.declare('yyl_remotion', '渲染动态讲解素材', ['构建 Remotion 工程与章节排版', '逐章静帧渲染', 'FFmpeg 30fps 动态合成 MP4' if mode == 'render' else '核对静帧预览清单', '打包源码 ZIP 与媒体校验'])
    progress.advance(0, 15)
    if mode not in ("stills", "render"):
        raise ValueError("请选择静帧预览或渲染视频")
    started = time.monotonic()
    info = plan(params)
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    signature = hashlib.sha256(json.dumps(info, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    manifest = folder / "render-manifest.json"
    previous = json.loads(manifest.read_text()) if manifest.is_file() else {}
    fresh = previous.get("input_hash") != signature
    if fresh and (folder / "explainer-16x9.mp4").exists():
        (folder / "explainer-16x9.mp4").unlink()
    write_project(folder, info)
    jobs = []
    for index in range(len(info["chapters"])):
        target = folder / "preview-stills" / f"still-{index+1:02d}.png"
        if fresh or not target.is_file():
            document = target.with_suffix('.html')
            document.write_text(still_html(info, index))
            jobs.append(dict(url=document.resolve().as_uri(), output=str(target.resolve()), width=1920, height=1080, scale=1))
    for index, job in enumerate(jobs):
        yyl_thumbnail.render_html([job], renderer)
        progress.advance(1, 20+42*(index+1)/len(jobs), unit_current=index+1, unit_total=len(jobs), unit_label="章静帧")
    if mode == "render" and not (folder / "explainer-16x9.mp4").is_file():
        try:
            progress.advance(2, 70)
            render_video(folder, info)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("本机 FFmpeg 视频渲染未完成；静帧与可编辑源码已保留") from exc
    rendered = (folder / "explainer-16x9.mp4").is_file()
    elapsed = round(time.monotonic() - started, 2)
    note = f"# 渲染记录\n\n{info['strength']}；{info['theme']['id']}；{info['layout']}。\n\n1920×1080，30 fps，{info['total_frames']} 帧，预计 {info['duration_seconds']:.2f} 秒。\n\n每章节静帧已生成，文字仍需人工检查。网页视频由 Chrome 静帧与 FFmpeg 帧级推近、淡入淡出合成；完整 Remotion 工程可另行安装依赖编辑和渲染，两条渲染路径的动画不完全相同。\n\n视频：{'explainer-16x9.mp4（无声）' if rendered else '尚未渲染'}。本次耗时 {elapsed} 秒；不承诺长视频 3 秒完成。\n\n音频与字幕在第 5 步后期加入。本步未生成 TTS。\n\n源码使用方法：进入 remotion，运行 npm install、npm run lint、npm run studio 或 npm run render。\n"
    (folder / "notes.md").write_text(note)
    with (folder / 'notes.md').open('a') as output:
        output.write('\nExecution Strength: ' + info['execution_strength_line'] + '\n\n已生成静帧：\n' + '\n'.join('- preview-stills/' + f'still-{i+1:02d}.png' for i in range(len(info['chapters']))) + '\n\nRemotion 输出路径：remotion/out/explainer-16x9.mp4（源码渲染后生成）；本地动态预演路径：explainer-16x9.mp4。\n')
    result = {"status": "ready", "mode": mode, "theme": info["theme"]["id"], "layout": info["layout"], "strength": info["strength"],
              "duration_seconds": info["duration_seconds"], "total_frames": info["total_frames"], "fps": 30, "width": 1920, "height": 1080,
              "renderer": "chrome-ffmpeg", "silent": True, "elapsed_seconds": elapsed, "input_hash": signature,
              "stills": ["preview-stills/" + f"still-{i+1:02d}.png" for i in range(len(info["chapters"]))],
              "video": "explainer-16x9.mp4" if rendered else None, "source_zip": "remotion-source.zip", "script": info["script"]}
    result['execution_strength_line'] = info['execution_strength_line']
    result['native_files'] = {str(file.relative_to(folder)): file.read_text(encoding='utf-8') for file in sorted(folder.rglob('*')) if file.is_file() and file.suffix in ('.md', '.tsx', '.ts', '.css')}
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    progress.advance(3, 95)
    with zipfile.ZipFile(folder / "remotion-source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for file in folder.rglob('*'):
            if file.is_file() and not file.is_symlink() and 'node_modules' not in file.parts and file.suffix not in ('.zip', '.mp4') and not file.name.startswith('.'):
                archive.write(file, file.relative_to(folder))
    progress.advance(3, 100)
    return result
