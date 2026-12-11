"""Persisted five-step workshop; subprocess work never holds a SQLite write lock."""
from . import operation_progress as progress
import hashlib
import importlib
import inspect
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import threading
import time
from urllib.parse import quote, unquote
import uuid
import zipfile

from . import materials, reference_local, fusion_media, yyl_remotion, yyl_thumbnail
try:
    from . import operation_progress as _progress
except ImportError:
    _progress = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS yyl_workflow_project(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
 current_step INTEGER NOT NULL DEFAULT 1, revision INTEGER NOT NULL DEFAULT 1,
 body TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS yyl_external_reference(
 id TEXT PRIMARY KEY, body TEXT NOT NULL, saved_at REAL NOT NULL
);
"""
_locks = {}
_locks_guard = threading.Lock()
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".mp4": "video/mp4",
               ".zip": "application/zip", ".m4a": "audio/mp4", ".srt": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}


def initialize(store):
    with store.connect() as con:
        con.executescript(SCHEMA)


def _module(name):
    try:
        return importlib.import_module('.' + name, __package__)
    except ModuleNotFoundError as exc:
        if exc.name != __package__ + '.' + name:
            raise
        return None


def root(store, project_id):
    if not isinstance(project_id, str) or not re.fullmatch(r"[a-f0-9]{32}", project_id):
        raise ValueError("项目编号无效")
    base = Path(store.path).parent / "yyl_artifacts"
    target = base / project_id
    if base.is_symlink() or target.is_symlink():
        raise ValueError("工坊目录不能是符号链接")
    return target


def media_url(project_id, name):
    return f"/api/yyl-studio/media/{project_id}/" + quote(str(name), safe='/')


def safe_file(store, project_id, name):
    base = root(store, project_id)
    name = unquote(name)
    relative = Path(name)
    if not name or relative.is_absolute() or '\\' in name or any(p in ('.', '..', '') for p in name.split('/')):
        raise ValueError("媒体路径无效")
    current = base
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("媒体路径不能包含符号链接")
    if not current.is_file() or not current.resolve().is_relative_to(base.resolve()) or current.suffix.lower() not in MEDIA_TYPES:
        raise LookupError("媒体文件不存在")
    return current


def _project(row):
    from .yyl_teardown import normalize_identity
    result = json.loads(row["body"])
    result.update({key: row[key] for key in ('id', 'title', 'status', 'current_step', 'revision', 'created_at', 'updated_at')})
    return normalize_identity(result, preserve_locations=True)


def get_project(store, project_id):
    root(store, project_id)
    with store.connect() as con:
        row = con.execute('SELECT * FROM yyl_workflow_project WHERE id=?', (project_id,)).fetchone()
    if not row:
        raise LookupError("工坊项目不存在")
    return _project(row)


def _save(store, project, expected):
    project["revision"] = expected + 1
    project["updated_at"] = time.time()
    with store.tx() as con:
        changed = con.execute('UPDATE yyl_workflow_project SET title=?,status=?,current_step=?,revision=?,body=?,updated_at=? WHERE id=? AND revision=?',
                              (project['title'], project['status'], project['current_step'], project['revision'],
                               json.dumps(project, ensure_ascii=False), project['updated_at'], project['id'], expected)).rowcount
    if not changed:
        raise ValueError("项目已在另一窗口更新，请刷新后重试")
    return project


def _list_structure_reports(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_structure_report'").fetchone():
        return []
    rows = con.execute("SELECT id, content_id, version, created_at, payload FROM video_structure_report ORDER BY created_at DESC LIMIT 50").fetchall()
    out = []
    for r in rows:
        try:
            body = json.loads(r["payload"])
            out.append(dict(
                id=r["id"],
                content_id=r["content_id"],
                version=r["version"],
                created_at=r["created_at"],
                title=str(body.get("title") or r["content_id"] or r["id"]).strip()[:140],
                platform=body.get("platform") or "web",
            ))
        except (ValueError, TypeError):
            continue
    return out


def _convert_structure_report(con, report_id):
    if not isinstance(report_id, str) or not 1 <= len(report_id) <= 128:
        raise ValueError("结构报告 ID 无效")
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_structure_report'").fetchone():
        raise LookupError("结构拆解库尚未初始化")
    row = con.execute("SELECT id, content_id, version, created_at, payload FROM video_structure_report WHERE id=?", (report_id,)).fetchone()
    if not row:
        raise LookupError("所选结构拆解报告不存在")
    payload = json.loads(row["payload"])
    dims = {d.get("key"): d for d in (payload.get("dimensions") or []) if isinstance(d, dict)}
    ev_map = {e.get("id"): e for e in (payload.get("evidence") or []) if isinstance(e, dict) and e.get("id")}
    dim_val = lambda key, default="未获取": str((dims.get(key) or {}).get("value") or default).strip()
    timeline = []
    for key, label in (("opening", "开场钩子"), ("narrative", "叙事推进"), ("knowledge", "核心干货"), ("visual_frequency", "画面切换"), ("ending", "收尾转化"), ("interaction", "互动引导")):
        d = dims.get(key)
        if not d or not d.get("value"):
            continue
        eids = [eid for eid in (d.get("evidence_ids") or []) if eid in ev_map]
        span = "未获取"
        spoken = ""
        if eids:
            ev = ev_map[eids[0]]
            s0, s1 = ev.get("start", ev.get("start_sec")), ev.get("end", ev.get("end_sec"))
            if isinstance(s0, (int, float)) and isinstance(s1, (int, float)):
                span = f"{round(s0, 1)}–{round(s1, 1)}s"
            spoken = str(ev.get("quote") or ev.get("text") or "").strip()
        timeline.append(dict(
            segment=label,
            time_range=span,
            visual=str(d.get("value") or "").strip()[:300],
            spoken=spoken[:300] or "按原片同期口播推进",
            synergy=str(d.get("reason") or "音画同步推进").strip()[:200],
            why_effective=str(d.get("reason") or "结构拆解库已核验观察").strip()[:240],
        ))
    if not timeline:
        timeline.append(dict(segment="主体结构", time_range="全片", visual=dim_val("cover", "主画面展示"), spoken="按改编主题口播推进", synergy="音画配合", why_effective="结构库提取"))
    adaptations = payload.get("adaptation") or payload.get("adaptations") or []
    steps = (adaptations[0].get("steps") if adaptations and isinstance(adaptations[0], dict) else None) or []
    adapted = "\n".join(str(s).strip() for s in steps if str(s).strip()) or f"围绕《{payload.get('title') or '核心主题'}》提炼一个可验证步骤，先给对比结论，再演示操作并引导复核。"
    duration = None
    dur_match = re.search(r"(\d+(?:\.\d+)?)", dim_val("duration", ""))
    if dur_match:
        duration = float(dur_match[1])
    title = str(payload.get("title") or row["content_id"] or "结构库拆解报告").strip()
    md = (
        f"# 结构库报告：{title}\n\n- 平台：{payload.get('platform') or 'web'}\n- 链接：{payload.get('url') or '未获取'}\n- 报告版本：v{row['version']}\n\n"
        f"## 一、可复用爆款公式\n- **选题公式**：{dim_val('knowledge', title)}\n- **结构公式**：{dim_val('narrative', '钩子 → 演示 → 收尾')}\n"
        f"- **视觉钩子公式**：{dim_val('opening', dim_val('cover', '开场直给核心画面'))}\n- **剪辑节奏公式**：{dim_val('visual_frequency', '按段落节拍切换')}\n\n"
        f"### 原创改编脚本\n{adapted}\n"
    )
    return dict(
        status="completed",
        source_kind="structure_report",
        report_id=row["id"],
        content_id=row["content_id"],
        title=title,
        platform=payload.get("platform") or "web",
        url=payload.get("url"),
        formula=dict(
            topic_formula=dim_val("knowledge", title),
            structure_formula=dim_val("narrative", "开场钩子 → 核心演示 → 结果验证 → 结尾召唤"),
            title_cover_formula=dim_val("cover", "突出核心反差与明确主题"),
            visual_hook_formula=dim_val("opening", "前 3 秒展示核心画面锚点"),
            pacing_formula=dim_val("visual_frequency", "按关键动作节点切镜"),
            adaptation_example=dict(new_title=title + " · 同结构改编", target_duration_seconds=int(duration or 30), spoken_script=adapted, visual_plan=dim_val("visual_contrast", "清晰主次对比构图")),
        ),
        timeline_alignment=timeline,
        persona=dict(tags=["结构库报告"], audio_memory="清晰实操口播", visual_memory=dim_val("people", "固定主体出镜与演示画面"), positioning=dim_val("knowledge", "实用教学拆解")),
        top_3_takeaways=[dim_val("opening", "开场直给锚点"), dim_val("narrative", "按步骤清晰递进"), dim_val("ending", "结尾给出可执行动作")],
        next_action="在导演视频提示词步骤选择同结构改编或原片还原，生成分段提示词。",
        adapted_script=adapted,
        full_transcript="\n".join(r["spoken"] for r in timeline if r["spoken"] != "按原片同期口播推进") or adapted,
        metrics_summary=dict(duration_seconds=duration),
        markdown_report=md,
    )


def snapshot(store, project_id=None):
    initialize(store)
    from . import video_structures
    with store.connect() as con:
        rows = con.execute("SELECT * FROM yyl_workflow_project ORDER BY updated_at DESC LIMIT 100").fetchall()
        first = video_structures.candidates(con)
        candidates = first.get('items', [])
        if first.get('pages', 1) > 1:
            candidates += video_structures.candidates(con, {'page': 2}).get('items', [])[:5]
        credentials = reference_local.credentials(con)
        structure_reports = _list_structure_reports(con)
    projects = [_project(row) for row in rows]
    selected = next((p for p in projects if p['id'] == project_id), None) if project_id else next((p for p in projects if p['status'] != 'archived'), None)
    if project_id and selected is None:
        selected = get_project(store, project_id)
    teardown = _module('yyl_teardown')
    deps = teardown.check_deps() if teardown else {"breakdown": {"available": False, "note": "拆解模块尚未合入；可先手动填写脚本"}}
    providers = teardown.providers(credentials)
    return {"projects": [{k: p[k] for k in ('id', 'title', 'status', 'current_step', 'revision', 'updated_at')} for p in projects],
            "project": selected, "deps": deps, "providers": providers,
            "speeds": [dict(id=key, label=label, default=key == 'deep') for key, label in teardown.SPEEDS.items()],
            "candidates": candidates, "benchmark_archives": benchmark_archives(store), "structure_reports": structure_reports,
            "media_deps": {"chrome": bool(yyl_thumbnail.chrome_binary()), "node": bool(yyl_thumbnail.node_binary()),
                           "swift": Path('/usr/bin/swift').is_file(), "ffmpeg": bool(materials.find_ffmpeg())}}


def _invoke(fn, store, project, params):
    """Named argument adapter while the independently developed modules merge."""
    values = dict(params)
    values.update(store=store, project=project, project_id=project.get('id'), params=params, data=params,
                  options=params, payload=params, body=params, out_dir=root(store, project['id']) if project.get('id') else None,
                  output_dir=root(store, project['id']) if project.get('id') else None,
                  script=params.get('script', project.get('script', '')))
    kwargs = {}
    for name, parameter in inspect.signature(fn).parameters.items():
        if name in values:
            kwargs[name] = values[name]
        elif parameter.default is inspect.Parameter.empty and parameter.kind not in (inspect.Parameter.VAR_KEYWORD, inspect.Parameter.VAR_POSITIONAL):
            raise ValueError('步骤接口缺少参数：' + name)
    return fn(**kwargs)


def _spoken(project):
    return str(project.get('script') or project.get('inputs', {}).get('2', {}).get('script_text') or project.get('inputs', {}).get('2', {}).get('script') or project.get('step1', {}).get('adapted_script') or project.get('step3', {}).get('script') or '').strip()


def _breakdown_params(params):
    mapped = dict(params)
    for key in ('content_id', 'url', 'pasted_text'):
        if isinstance(mapped.get(key), str):
            mapped[key] = mapped[key].strip()
    if params.get('video_base64'):
        mapped['file'] = params['video_base64']
        mapped['extension'] = params.get('video_ext') or params.get('extension') or 'mp4'
    if not mapped.get('source_mode'):
        for key, mode in (('file', 'upload'), ('content_id', 'content'), ('url', 'url'), ('pasted_text', 'paste')):
            value = mapped.get(key)
            if value and (not isinstance(value, str) or value.strip()):
                mapped['source_mode'] = mode
                break
    return mapped


def _prompt_params(params, project, store=None):
    mapped = dict(params)
    reuse_mode = params.get('reuse_mode', 'adapt')
    if reuse_mode not in ('adapt', 'recreate'):
        raise ValueError('无效复用模式')
    mapped['reuse_mode'] = reuse_mode
    mapped['use_breakdown'] = params.get('use_breakdown', True) is not False
    step1 = project.get('step1') if isinstance(project.get('step1'), dict) else {}
    fallback_text = _spoken(project)
    if reuse_mode == 'recreate' and mapped['use_breakdown'] and step1:
        fallback_text = step1.get('full_transcript') or fallback_text
    mapped['script_text'] = params.get('script_text') or params.get('script') or fallback_text
    gear = params.get('gear') or params.get('tier', 'short')
    mapped['gear'] = {'short': 'short_video', 'cinema': 'cinematic'}.get(gear, gear)
    style = params.get('short_style') or params.get('writing', 'B')
    mapped['short_style'] = {'A': 'one_take', 'B': 'multi_shot'}.get(style, style)
    tool = params.get('tool', 'seedance-2.5')
    mapped['tool'] = {'seedance-2.5': 'seedance_2_5', 'seedance-2.0': 'seedance_2_0'}.get(tool, tool)
    tone = params.get('tone', 'phone')
    mapped['tone'] = {'cinematic': 'cinema'}.get(tone, tone)
    if store is not None and isinstance(project.get('id'), str) and re.fullmatch(r'[a-f0-9]{32}', project['id']):
        mapped['project_dir'] = str(root(store, project['id']))
    refs = params.get('references', [])
    if not isinstance(refs, list) or any(not isinstance(row, dict) for row in refs):
        raise ValueError('参考图绑定须为对象列表')
    mapped['references'] = [dict(row, slot=row.get('slot') or row.get('image') or f'图片{i+1}')
                            for i, row in enumerate(refs)
                            if any(str(row.get(k) or '').strip() for k in ('lock', 'exclude'))]
    return mapped


def _benchmarks_dir(store):
    if os.environ.get('YYL_BENCHMARKS_DIR'):
        return Path(os.environ['YYL_BENCHMARKS_DIR']).expanduser()
    repository_data = Path(__file__).resolve().parents[1] / 'data'
    return None if Path(store.path).resolve().is_relative_to(repository_data) else Path(store.path).parent / 'benchmarks'


def _archive_root(store):
    configured = _benchmarks_dir(store)
    repository = Path(__file__).resolve().parents[1] / 'benchmarks'
    return configured if configured and (configured.exists() or os.environ.get('YYL_BENCHMARKS_DIR')) else repository


def _archive_file(store, relative):
    base = _archive_root(store)
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute() or '\\' in relative or any(p in ('.', '..', '') for p in relative.split('/')):
        raise ValueError('存档路径无效')
    path = base
    if base.is_symlink():
        raise ValueError('存档目录不能是符号链接')
    for part in Path(relative).parts:
        path /= part
        if path.is_symlink():
            raise ValueError('存档路径不能包含符号链接')
    if path.suffix.lower() != '.md' or not path.is_file() or not path.resolve().is_relative_to(base.resolve()) or path.stat().st_size > 2000000:
        raise ValueError('存档不存在或过大')
    return path


def benchmark_archives(store):
    base = _archive_root(store)
    if not base.is_dir() or base.is_symlink():
        return []
    items = []
    for file in sorted(base.rglob('*.md')):
        relative = str(file.relative_to(base))
        try:
            safe = _archive_file(store, relative)
            first = safe.read_text(encoding='utf-8').splitlines()[0]
            items.append(dict(archive_relpath=relative, title=first.lstrip('# ').strip() or file.stem, bytes=safe.stat().st_size))
        except (ValueError, OSError, UnicodeError, IndexError):
            continue
    return items


def _external_media(store, project, result):
    """Copy a real archived JPEG into the project's guarded media directory."""
    folder = root(store, project['id'])
    folder.mkdir(parents=True, exist_ok=True)
    urls = []
    for name in result.get('contact_sheet_paths', []):
        item = _external_media(store, project, {'contact_sheet_path': name})
        if item.get('contact_sheet_url'):
            urls.append(item['contact_sheet_url'])
    if urls:
        result['contact_sheet_urls'] = urls
        result['contact_sheet_url'] = urls[0]
        return result
    for key in ('contact_sheet', 'contact_sheet_path'):
        if isinstance(result.get(key), str):
            path = Path(result[key])
            if not path.is_file() or path.is_symlink() or path.suffix.lower() not in ('.jpg', '.jpeg'):
                continue
            if not 4 <= path.stat().st_size <= 20 * 1024 * 1024:
                continue
            with path.open('rb') as source:
                if source.read(3) != b'\xff\xd8\xff':
                    continue
            if not path.resolve().is_relative_to(folder.resolve()):
                copied = folder / ('contact-sheet-' + uuid.uuid4().hex[:8] + '.jpg')
                shutil.copyfile(path, copied)
                path = copied
            result['contact_sheet_url'] = media_url(project['id'], path.resolve().relative_to(folder.resolve()))
            result['contact_sheet_urls'] = [result['contact_sheet_url']]
            break
    return result


def _invalidate(project, after):
    for step in range(after + 1, 6):
        if project.get('step' + str(step)):
            project['step' + str(step)]['stale'] = True


def write(store, data, role='editor'):
    if role not in ('editor', 'admin'):
        raise PermissionError("需要编辑权限")
    initialize(store)
    from .yyl_teardown import model_options
    action = data.get('action')
    if action == 'create_project':
        title = str(data.get('title') or '未命名作品').strip()[:120]
        ident, now = uuid.uuid4().hex, time.time()
        project = dict(id=ident, title=title, status='active', current_step=1, revision=1,
                       created_at=now, updated_at=now, script='', inputs={}, model_config=model_options(data))
        with store.tx() as con:
            con.execute('INSERT INTO yyl_workflow_project VALUES(?,?,?,?,?,?,?,?)',
                        (ident, title, 'active', 1, 1, json.dumps(project, ensure_ascii=False), now, now))
        return {'project': project}
    ident = data.get('project_id')
    root(store, ident)
    with _locks_guard:
        lock = _locks.setdefault((store.path, ident), threading.Lock())
    if not lock.acquire(blocking=False):
        raise ValueError("这个项目正在生成，请等待当前步骤结束")
    try:
        project = get_project(store, ident)
        revision = project['revision']
        if data.get('revision') is not None and data['revision'] != revision:
            raise ValueError("项目已更新，请刷新后重试")
        project['model_config'] = model_options({**project.get('model_config', {}),
                                                **{k: data[k] for k in ('provider', 'speed') if k in data}})
        if action == 'archive_project':
            project['status'] = 'archived'
        elif action == 'load_benchmark_archive':
            from . import yyl_teardown
            progress.declare('yyl_archive', '载入对标拆解报告', ['校验存档路径', '读取原版报告与完整转写', '复制原文与提取改编脚本', '保存项目与报告版本'])
            progress.advance(0, 15)
            if project['status'] == 'archived':
                raise ValueError('已归档项目不能载入报告')
            path = _archive_file(store, data.get('archive_relpath'))
            progress.advance(1, 40)
            result = yyl_teardown.load_archive(path)
            base_root = _archive_root(store).resolve()
            sibling_sheets = [str(jpg) for jpg in sorted(path.parent.glob('assets-*/contact-sheet.jpg'))
                              if not jpg.is_symlink() and jpg.resolve().is_relative_to(base_root)]
            if sibling_sheets and not result.get('contact_sheet_paths'):
                result['contact_sheet_paths'] = sibling_sheets[:4]
                result['contact_sheet_path'] = sibling_sheets[0]
            progress.advance(2, 70)
            folder = root(store, ident)
            folder.mkdir(parents=True, exist_ok=True)
            _external_media(store, project, result)
            target = folder / ('benchmark-' + uuid.uuid4().hex + '.md')
            target.write_text(result['markdown_report'], encoding='utf-8')
            result['markdown_url'] = media_url(ident, target.name)
            result['archive_relpath'] = data['archive_relpath']
            result['source_kind'] = 'archive'
            project['step1'] = result
            target_step = int(data['target_step']) if data.get('target_step') in (1, 2, '1', '2') else 1
            project['current_step'] = target_step
            adapted = result.get('adapted_script') or result['formula']['adaptation_example']['spoken_script']
            project['script'] = adapted
            project.setdefault('inputs', {}).setdefault('2', {})['script'] = adapted
            project['inputs']['2']['use_breakdown'] = True
            project['inputs']['2'].pop('script_text', None)
            _invalidate(project, 1)
            progress.advance(3, 95)
        elif action == 'load_structure_report':
            progress.declare('yyl_structure_load', '载入结构拆解库报告', ['校验结构报告版本', '提取时间轴维度与改编方案', '挂载至导演提示词工作台'])
            progress.advance(0, 20)
            if project['status'] == 'archived':
                raise ValueError('已归档项目不能载入报告')
            with store.connect() as con:
                result = _convert_structure_report(con, data.get('report_id'))
            progress.advance(1, 65)
            folder = root(store, ident)
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / ('structure-report-' + uuid.uuid4().hex + '.md')
            target.write_text(result['markdown_report'], encoding='utf-8')
            result['markdown_url'] = media_url(ident, target.name)
            project['step1'] = result
            target_step = int(data['target_step']) if data.get('target_step') in (1, 2, '1', '2') else 2
            project['current_step'] = target_step
            project['script'] = result['adapted_script']
            project.setdefault('inputs', {}).setdefault('2', {})['script'] = result['adapted_script']
            project['inputs']['2']['use_breakdown'] = True
            project['inputs']['2'].pop('script_text', None)
            _invalidate(project, 1)
            progress.advance(2, 95)
        elif action == 'rewrite_step2_segment':
            if project['status'] == 'archived':
                raise ValueError('已归档项目不能继续生成')
            module = _module('yyl_prompt')
            if not module or not hasattr(module, 'rewrite_segment'):
                raise ValueError('单段重写模块尚未就绪')
            folder = root(store, ident)
            folder.mkdir(parents=True, exist_ok=True)
            updated = module.rewrite_segment(
                store, project,
                {**project.get('model_config', {}), **data, 'project_dir': str(folder)},
                role,
            )
            updated['stale'] = False
            updated['generated_at'] = time.time()
            updated.pop('request_hash', None)
            project['step2'] = updated
            project['current_step'] = 2
            _invalidate(project, 2)
        elif action == 'draft_step4_brief':
            result = yyl_thumbnail.draft_brief(store, project, {**project['model_config'], **data}, role)
            project.setdefault('inputs', {}).setdefault('4', {}).update(result['brief'])
            project['inputs']['4']['brief_json'] = result['brief_json']
            project['step4_brief'] = result
            project['current_step'] = 4
            _invalidate(project, 3)
            progress.advance(3, 95, '保存封面 brief 与品牌清单')
        elif action == 'update_project':
            if 'title' in data:
                project['title'] = str(data['title']).strip()[:120] or '未命名作品'
            if 'script' in data:
                script = str(data['script'])
                if len(script) > 30000:
                    raise ValueError('脚本过长')
                if script != project.get('script'):
                    _invalidate(project, 1)
                project['script'] = script
            if 'current_step' in data:
                step = int(data['current_step'])
                if step not in range(1, 6):
                    raise ValueError('步骤需要是 1–5')
                project['current_step'] = step
            if 'inputs' in data:
                if not isinstance(data['inputs'], dict) or len(json.dumps(data['inputs'])) > 150000:
                    raise ValueError('表单内容无效或过长')
                for key, value in data['inputs'].items():
                    if key not in ('1', '2', '3', '4', '5') or not isinstance(value, dict):
                        raise ValueError('表单步骤无效')
                    project.setdefault('inputs', {})[key] = {k: v for k, v in value.items() if not k.endswith('base64')}
        else:
            match = re.fullmatch(r'run_step([1-5])_(breakdown|prompts|remotion|thumbnail|bundle)', str(action))
            if action == 'sync_step1_to_pool':
                module = _module('yyl_teardown')
                fn = (getattr(module, 'sync_to_pool', None) or getattr(module, 'sync_step1_to_pool', None)) if module else None
                if not fn:
                    raise ValueError('参考池同步模块尚未就绪，请在合入拆解模块后重试')
                with store.tx() as con:
                    result = fn(con, project.get('step1') or {}, role)
                project.setdefault('step1', {})['pool_sync'] = result
                return {'project': _save(store, project, revision)}
            if not match or action not in ('run_step1_breakdown', 'run_step2_prompts', 'run_step3_remotion', 'run_step4_thumbnail', 'run_step5_bundle'):
                raise ValueError('工坊操作无效')
            step = int(match[1])
            if project['status'] == 'archived':
                raise ValueError('已归档项目不能继续生成')
            params = {**project.get('inputs', {}).get(str(step), {}), **project['model_config'], **data}
            if step == 2:
                params['script'] = params.get('script_text') or params.get('script') or _spoken(project)
            if step in (2, 3) and not params.get('script'):
                params['script'] = _spoken(project)
            if step in (2, 3) and params.get('script'):
                project['script'] = params['script']
            params.setdefault('title', project['title'])
            fingerprint_body = {k: v for k, v in params.items() if k not in ('revision', 'project_id', 'action')}
            if step == 2 and params.get('use_breakdown', True) is not False and isinstance(project.get('step1'), dict):
                s1 = project['step1']
                fingerprint_body['_step1_anchor'] = s1.get('archive_path') or s1.get('report_id') or (s1.get('markdown_report') or '')[:512]
            fingerprint = hashlib.sha256(json.dumps(fingerprint_body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            old = project.get('step' + str(step), {})
            if old.get('request_hash') == fingerprint and not old.get('stale') and old.get('status') in ('ready', 'completed'):
                return {'project': project, 'cached': True}
            folder = root(store, ident)
            folder.mkdir(parents=True, exist_ok=True)
            if any(path.is_symlink() for path in folder.rglob('*')):
                raise ValueError('项目素材不能包含符号链接')
            if step == 1:
                module = _module('yyl_teardown')
                result = module.run_breakdown(store, project, _breakdown_params(params), role,
                                              benchmarks_dir=_benchmarks_dir(store)) if module else {
                    'status': 'needs_paste', 'note': '拆解模块尚未合入。可以粘贴已核对的字幕，或先到第 2 步编辑原创脚本。',
                    'transcript': params.get('transcript', params.get('pasted_text', ''))}
                _external_media(store, project, result)
                if result.get('markdown_report'):
                    report_file = folder / ('benchmark-' + uuid.uuid4().hex + '.md')
                    report_file.write_text(result['markdown_report'], encoding='utf-8')
                    result['markdown_url'] = media_url(ident, report_file.name)
                example = (result.get('formula') or {}).get('adaptation_example') or {}
                adapted = example.get('spoken_script') or result.get('adapted_script') or result.get('adaptation_script') or result.get('original_script')
                if result.get('message'):
                    result.setdefault('note', result['message'])
                if adapted and isinstance(adapted, str):
                    result['adapted_script'] = adapted
                    project['script'] = adapted
                    inputs2 = project.setdefault('inputs', {}).setdefault('2', {})
                    inputs2['script'] = adapted
                    inputs2.pop('script_text', None)
            elif step == 2:
                module = _module('yyl_prompt')
                if not module:
                    result = {'status': 'unavailable', 'note': '导演提示词模块尚未合入。脚本已保存，可直接跳到动态片段或封面。', 'segments': []}
                else:
                    mapped = _prompt_params(params, project, store=store)
                    result = module.generate_prompts(store, project, mapped, role)
                    validation = result.get('validation')
                    if validation is None:
                        validation = module.validate_prompts(markdown_text=result.get('full_markdown', ''), tone=mapped.get('tone', 'auto'))
                        result['validation'] = validation
                    if not isinstance(validation, dict) or validation.get('valid') is not True and not result.get('native_document'):
                        raise ValueError('导演提示词未通过硬约束自检，请调整脚本重试')
                    result['validated'] = validation.get('valid') is True
                    if mapped.get('script_text'):
                        project['script'] = mapped['script_text']
            elif step == 3:
                relative = 'remotion/' + uuid.uuid4().hex
                directory = folder / relative
                # Immutable runs preserve the last successful downloadable files on failure.
                try:
                    result = yyl_remotion.generate(directory, params, mode=params.get('mode', 'stills'))
                except Exception:
                    shutil.rmtree(directory, ignore_errors=True)
                    raise
                result['artifact_dir'] = relative
                result['preview_urls'] = [media_url(ident, relative + '/' + f) for f in result['stills']]
                result['video_url'] = media_url(ident, relative + '/' + result['video']) if result['video'] else None
                result['source_zip_url'] = media_url(ident, relative + '/' + result['source_zip'])
            elif step == 4:
                relative = 'thumbnails/' + uuid.uuid4().hex
                directory = folder / relative
                directory.mkdir(parents=True)
                previous = project.get('step4', {}).get('artifact_dir')
                if previous and not params.get('photo_base64'):
                    for name in ('brief.json','photo.png','photo.jpg','photo.jpeg','photo.webp','person-cut.png'):
                        file = folder / previous / name
                        if file.is_file() and not file.is_symlink():
                            shutil.copyfile(file, directory / name)
                try:
                    result = yyl_thumbnail.generate(directory, params)
                except Exception:
                    shutil.rmtree(directory, ignore_errors=True)
                    raise
                result['artifact_dir'] = relative
                for image in result['images']:
                    image['url'] = media_url(ident, relative + '/' + image['file'])
            else:
                result = build_bundle(store, project, params)
            if not isinstance(result, dict):
                raise ValueError('步骤返回结果不是结构化记录')
            result['request_hash'] = fingerprint
            result['stale'] = False
            result['generated_at'] = time.time()
            project['step' + str(step)] = result
            project['current_step'] = step
            project.setdefault('inputs', {})[str(step)] = {k: v for k, v in params.items() if not k.endswith('base64') and k not in ('action', 'project_id', 'revision', 'file')}
            if step == 4 and result.get('brief_json'):
                project['inputs']['4']['brief_json'] = result['brief_json']
            _invalidate(project, step)
        return {'project': _save(store, project, revision)}
    finally:
        lock.release()


def subtitle_shots(script, duration=None):
    sentences = [s.strip() for s in re.split(r'\n+|(?<=[。！？!?；;])', script) if s.strip()]
    if not sentences:
        return []
    weights = [max(5, len(s)) for s in sentences]
    total = max(len(sentences) * 500, round((duration or sum(weights) / 4.5) * 1000))
    cursor, shots = 0, []
    for i, (sentence, weight) in enumerate(zip(sentences, weights)):
        end = total if i == len(sentences) - 1 else cursor + round(total * weight / sum(weights))
        shots.append(dict(start_ms=cursor, end_ms=end, narration=sentence, subtitle=sentence))
        cursor = end
    return shots


def _markdown(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return '\n\n'.join(_markdown(x) for x in value)
    if isinstance(value, dict):
        return '\n\n'.join('### ' + str(k) + '\n\n' + _markdown(v) for k, v in value.items() if k not in ('request_hash', 'photo_base64'))
    return str(value) if value is not None else '未取得'


def _draft(title, shots, video, audio, duration):
    uid = lambda: str(uuid.uuid4()).upper()
    tracks, videos, audios, texts = [], [], [], []
    def segment(mid, start, length, kind, order):
        return dict(id=uid(), material_id=mid, target_timerange=dict(start=start, duration=length),
                    source_timerange=None if kind == 'text' else dict(start=0, duration=length), speed=1.0, volume=1.0,
                    visible=True, track_attribute=0, track_render_index=order, render_index=order, reverse=False,
                    extra_material_refs=[], uniform_scale=dict(on=True, value=1),
                    clip=dict(alpha=1, rotation=0, scale=dict(x=1,y=1), transform=dict(x=0,y=-0.75 if kind=='text' else 0), flip=dict(horizontal=False,vertical=False)))
    def track(name, kind, segments):
        tracks.append(dict(id=uid(), type=kind, name=name, attribute=0, flag=0, segments=segments))
    length = round(duration * 1000000)
    if video:
        ident = uid()
        videos.append(dict(id=ident, type='video', path='assets/video/explainer-16x9.mp4', material_name='explainer-16x9.mp4',
                           width=1920,height=1080,duration=length,crop_ratio='free',crop_scale=1,
                           crop=dict(upper_left_x=0,upper_left_y=0,upper_right_x=1,upper_right_y=0,lower_left_x=0,lower_left_y=1,lower_right_x=1,lower_right_y=1)))
        track('16:9 动态讲解', 'video', [segment(ident, 0, length, 'video', 0)])
    subtitles = []
    for shot in shots:
        ident, text = uid(), shot['subtitle']
        content = json.dumps(dict(text=text,styles=[dict(range=[0,len(text)],size=8,fill=dict(content=dict(solid=dict(color=[1,1,1]))))]), ensure_ascii=False)
        texts.append(dict(id=ident,type='text',content=content,font_size=8,text_color='#FFFFFF',alignment=1,line_spacing=0.02,letter_spacing=0,font_path='',font_id='',check_flag=7,global_alpha=1))
        subtitles.append(segment(ident, shot['start_ms']*1000, (shot['end_ms']-shot['start_ms'])*1000, 'text', 1))
    track('口播字幕', 'text', subtitles)
    if audio:
        ident = uid()
        audios.append(dict(id=ident,type='extract_music',path='assets/audio/reference_voice.m4a',name='中文参考口播',duration=length,volume=1))
        track('中文参考口播', 'audio', [segment(ident, 0, length, 'audio', 2)])
    mats = dict(videos=videos,texts=texts,audios=audios)
    for key in ('material_animations','speeds','canvases','sound_channel_mappings','audio_fades','audio_effects','beats','effects','filters','stickers','transitions','video_effects','text_templates','loudnesses','drafts','images','masks','placeholders','shapes','time_marks','audio_balances','audio_track_indexes','chromas','digital_humans','flowers','green_screens','handwrites','hsl','material_colors','multi_language_refs','primary_color_wheels','smart_crops','vocal_separations'):
        mats[key] = []
    return dict(id=uid(),name=title,version=360000,new_version='110.0.0',duration=length,fps=30,
                canvas_config=dict(width=1920,height=1080,ratio='16:9'),color_space=0,config=dict(maintrack_adsorb=True),
                materials=mats,tracks=tracks,platform=dict(app_id=3704,app_version='11.8.0',os='mac',os_version=''),
                source='default',cover=None,create_time=0,update_time=0,relationships=[],keyframe_graph_list=[],
                keyframes={k:[] for k in ('adjusts','audios','effects','filters','handwrites','stickers','texts','videos')})


def build_bundle(store, project, params):
    progress.declare('yyl_bundle', '打包后期终混 ZIP', ['生成 SRT 字幕时间轴', '合成中文参考配音轨' if params.get('with_voice') else '核对音频素材与配音选项', '编译剪映 11.8 双格式草稿', '打包五目录收口 ZIP'])
    progress.advance(0, 20)
    folder = root(store, project['id'])
    bundle = folder / ('bundle-' + uuid.uuid4().hex)
    names = ['01_爆款拆解与口播字幕','02_导演分段视频提示词','03_Remotion_16x9动态讲解','04_高点击三比例封面','05_剪映草稿与后期混音核对单']
    dirs = [bundle / n for n in names]
    for directory in dirs:
        directory.mkdir(parents=True)
    script = str(params.get('script') or _spoken(project))
    if not script:
        raise ValueError('请先在第 2 步或第 3 步填写口播脚本，才能生成字幕收口包')
    remotion_dir = folder / project.get('step3', {}).get('artifact_dir', 'remotion')
    video = remotion_dir / 'explainer-16x9.mp4'
    video_ready = video.is_file() and not project.get('step3', {}).get('stale')
    duration = project.get('step3', {}).get('duration_seconds') if video_ready else None
    voice, notes = None, []
    progress.advance(1, 50)
    if params.get('with_voice'):
        voices = fusion_media.voices()
        if voices:
            try:
                raw = dirs[0] / 'reference_voice.aiff'
                fusion_media.synthesize(script, raw, voices[0])
                voice = dirs[0] / 'reference_voice.m4a'
                fusion_media.ff('-i', raw, '-c:a', 'aac', '-b:a', '192k', voice)
                voice_duration = fusion_media.duration_ms(voice) / 1000
                if duration and abs(duration - voice_duration) > 1:
                    notes.append('参考口播与动态片段长度不同，请在后期调整画面停留；字幕按参考配音总时长估算。')
                duration = voice_duration
                raw.unlink()
            except ValueError:
                notes.append('本机参考配音生成失败，已保留其它资产，可自行录制口播。')
                voice = None
        else:
            notes.append('本机未安装中文系统语音，包内未生成参考口播。')
    shots = subtitle_shots(script, duration)
    duration = shots[-1]['end_ms'] / 1000
    step1, step2 = project.get('step1') or {}, project.get('step2') or {}
    (dirs[0] / 'benchmark_report.md').write_text(step1.get('markdown_report') or _markdown(step1 or {'说明': '此步已跳过，没有拆解报告'}))
    if step1.get('full_transcript'):
        (dirs[0] / 'full_transcript.txt').write_text(step1['full_transcript'])
    sheet_url = step1.get('contact_sheet_url')
    if sheet_url and sheet_url.startswith(media_url(project['id'], '')):
        sheet = safe_file(store, project['id'], sheet_url[len(media_url(project['id'], '')):])
        shutil.copyfile(sheet, dirs[0] / 'contact-sheet.jpg')
    (dirs[0] / 'spoken_script.txt').write_text(script)
    subtitles = fusion_media.srt(shots)
    (dirs[0] / 'subtitles.srt').write_text(subtitles)
    (dirs[1] / 'video_prompts.md').write_text(step2.get('full_markdown') or _markdown(step2 or {'说明': '此步已跳过，没有导演提示词'}))
    source = remotion_dir
    if source.is_dir() and not project.get('step3', {}).get('stale'):
        for file in source.rglob('*'):
            if file.is_file() and not file.is_symlink() and 'node_modules' not in file.parts and file.suffix != '.zip' and not file.name.startswith('.'):
                target = dirs[2] / file.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
    else:
        (dirs[2] / '本步未就绪.txt').write_text('动态讲解未生成或脚本已修改，请按需重新生成。')
    covers = []
    if not project.get('step4', {}).get('stale'):
        for name in ('cover-16x9.png','cover-4x3.png','cover-3x4.png','brief.json'):
            file = folder / project.get('step4', {}).get('artifact_dir', 'thumbnails') / name
            if file.is_file() and not file.is_symlink():
                shutil.copyfile(file, dirs[3] / name)
                covers.append(name)
    if not covers:
        (dirs[3] / '本步未就绪.txt').write_text('封面未生成或输入已修改。')
    assets = dirs[4] / 'assets'
    assets.mkdir()
    if video_ready:
        (assets / 'video').mkdir()
        shutil.copyfile(video, assets / 'video/explainer-16x9.mp4')
    if voice:
        (assets / 'audio').mkdir()
        shutil.copyfile(voice, assets / 'audio/reference_voice.m4a')
    progress.advance(2, 78)
    draft = _draft(project['title'], shots, video_ready, bool(voice), duration)
    if video_ready:
        actual = round(project['step3']['duration_seconds'] * 1000000)
        draft['materials']['videos'][0]['duration'] = actual
        draft['tracks'][0]['segments'][0]['target_timerange']['duration'] = actual
        draft['tracks'][0]['segments'][0]['source_timerange']['duration'] = actual
        draft['duration'] = max(draft['duration'], actual)
    for name in ('draft_content.json','draft_info.json'):
        (dirs[4] / name).write_text(json.dumps(draft, ensure_ascii=False, indent=2))
    (dirs[4] / 'install_draft.py').write_text(fusion_media.JIANYING_INSTALLER)
    (dirs[4] / 'subtitles.srt').write_text(subtitles)
    checklist = '# 后期剪辑与混音清单\n\n1. 解压整个包。请在剪映专业版 11.8 中新建空白草稿并返回首页。\n2. 在本目录运行 python3 install_draft.py --draft-folder "空白草稿完整路径" 先检查，确认后加 --apply。只安装到空白草稿，脚本自动备份并重连素材。\n3. 本包提供 draft_content.json 与 draft_info.json 双格式；尚未在剪映客户端验证导入，不保证版本兼容。\n4. 录制正式口播，参考 TTS 仅用于节奏核对；逐句校准 SRT 与画面，当前字幕时间是按字数估算。\n5. 根据转场和操作加入事件音效；配乐避让人声，检查无爆音。\n6. 终混参考 -14 LUFS 综合响度、真峰值不高于 -1 dBTP。可用 FFmpeg loudnorm 先测量、再按实测参数进行第二遍标准化。\n7. 检查中文字体、字幕安全区、画幅、封面和素材授权，完整播放后导出最终成片。\n\n' + '\n'.join(notes)
    (dirs[4] / '后期剪辑与混音清单.md').write_text(checklist)
    name = 'yyl-master-pack-' + project['id'] + '.zip'
    target = folder / name
    staging = target.with_suffix('.tmp')
    progress.advance(3, 95)
    with zipfile.ZipFile(staging, 'w', zipfile.ZIP_DEFLATED) as archive:
        for file in bundle.rglob('*'):
            if file.is_file() and not file.is_symlink():
                archive.write(file, file.relative_to(bundle))
        # The installer requires an assets directory even when the optional media steps were skipped.
        archive.writestr(names[4] + '/assets/', '')
    with zipfile.ZipFile(staging) as archive:
        if archive.testzip():
            raise ValueError('收口包校验失败')
        listing = archive.namelist()
    staging.replace(target)
    progress.advance(3, 100)
    shutil.rmtree(bundle)
    return {'status': 'ready', 'url': media_url(project['id'], name), 'file': name, 'assets': listing,
            'voice_ready': bool(voice), 'video_ready': video_ready, 'covers': covers, 'notes': notes,
            'import_verified': False, 'duration_seconds': duration}
