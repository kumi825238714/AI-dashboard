"""Turn an approved, timed storyboard into a version-bound Chinese director's package."""
from collections import Counter
from copy import deepcopy
import hashlib
import re
import time

from . import seedance_registry as registry
from .seedance_registry import asset_exists, initialize

VERSION = 'seedance-prompt/1'
PURPOSE_NAMES = {'subject':'人物或主体','scene':'场景','prop':'道具','motion':'动作','voice':'声音',
                 'first_frame':'首帧','last_frame':'尾帧','screen_recording':'实录画面','music':'后期配乐','sound_effect':'后期音效'}
DEFAULT_STYLE = {
    'subject':'同一位虚构的成年演示者，操作镜头用同一双手',
    'wardrobe':'纯色深蓝上衣；同一套无商标教具',
    'scene':'同一间简洁明亮的教学工作室，浅灰桌面',
    'lighting':'自然侧光从画面左侧入射，保持中性色温与肤色',
    'direction':'演示动作从画面左侧推进至右侧，保持轴线',
}
PLACEHOLDER = re.compile(r'(?:参考图|参考视频|参考音频|附件|素材文件)\s*[#＃]?\s*[0-9一二三四五六七八九十]+')
TIMELINE_KEYS = ('shot_id','start_ms','end_ms','narration','subtitle','core_point','source_ids')


FILE_MENTION = re.compile(r'[\w.-]+\.(?:png|jpe?g|webp|mov|mp4|wav|flac|mp3|m4a)(?![A-Za-z0-9])', re.I)


def _unbound_reference(description, files):
    text=description
    for filename in sorted({f['filename'] for f in files},key=len,reverse=True):
        text=text.replace(filename,'［已绑定文件］')
    return PLACEHOLDER.search(text) or FILE_MENTION.search(text)


def studio(c):
    initialize(c)
    models = registry.models(c)
    return dict(models=models,assets=registry.assets(c),checked_at=time.time(),
                model_status='已验证，可选择实测组合' if models else '缺少当前接入账户有效的模型能力回执')


def _options(value):
    if value is None:
        value={}
    if not isinstance(value,dict) or set(value)-{'model_id','ratio','resolution','audio_strategy','mode','bindings','consistency'}:
        raise ValueError('导演设置含未知字段')
    o = dict(model_id=None,ratio='9:16',resolution=None,audio_strategy='auto',mode=None,bindings=[],consistency={})
    o.update(deepcopy(value))
    for key in ('model_id','ratio','resolution','audio_strategy','mode'):
        if o[key] is not None and (not isinstance(o[key],str) or not o[key].strip() or len(o[key])>160):
            raise ValueError('无效导演设置 '+key)
    if not isinstance(o['ratio'],str) or not re.fullmatch(r'[1-9]\d{0,2}:[1-9]\d{0,2}',o['ratio']):
        raise ValueError('画幅请填写正整数比例，如 9:16')
    if o['audio_strategy'] not in ('auto','native','mixed','postproduction') or o['mode'] and o['mode'] not in registry.MODES:
        raise ValueError('声音策略或生成模式无效')
    style = o['consistency']
    if not isinstance(style,dict) or set(style)-set(DEFAULT_STYLE) or any(
            not isinstance(v,str) or not v.strip() or len(v)>300 for v in style.values()):
        raise ValueError('请填写有效的人物、服装、场景、光线和运动方向说明')
    if not isinstance(o['bindings'],list) or len(o['bindings'])>256:
        raise ValueError('请提供分镜素材绑定列表')
    for b in o['bindings']:
        if (not isinstance(b,dict) or set(b)!={'asset_id','shot_index','purpose'} or
                not isinstance(b['asset_id'],str) or len(b['asset_id'])>160 or type(b['shot_index']) is not int
                or not isinstance(b['purpose'],str) or b['purpose'] not in registry.PURPOSES):
            raise ValueError('素材绑定需要正确的素材 ID、镜头序号和用途')
    return o


def _review(script,board,check):
    if script.get('format_version')!='short-script-v1' or script.get('state')!='approved':
        check('script.state','缺少已审核的逐镜脚本','使用编剧工作台完成逐镜试读并由管理员审核当前脚本')
    if board.get('state')!='approved' or script.get('id')!=board.get('script_id') or script.get('version')!=board.get('script_version'):
        check('storyboard.state','分镜未通过审核或与脚本版本不一致','从当前已审核脚本建立分镜，审核当前分镜版本')
    for item,field in ((script,'script'),(board,'storyboard')):
        if item.get('current') is False:
            check(field+'.current','上游版本已变化','重新载入当前版本并复核')
    if not script.get('source_ids') or not script.get('core_point'):
        check('script.source_ids','缺少可追溯来源或核心知识点','返回脚本补齐来源和唯一核心知识点')
    if not script.get('validation',{}).get('measured_ok') or not script.get('validation',{}).get('can_submit'):
        check('script.timings','台词未完成实际试读或脚本校验未通过','逐镜测量当前台词、保留停顿，再提交审核')
    timings={r.get('shot_id'):r for r in script.get('timings',[]) if isinstance(r,dict)}
    reserve=script.get('timing_policy',{}).get('reserve_ms')
    for i,s in enumerate(script.get('shots') or []):
        line=s.get('narration')
        if not line:
            continue
        timing=timings.get(s.get('shot_id'),{})
        duration=timing.get('duration_ms')
        ev=timing.get('evidence') or {}
        hz,frames=ev.get('sample_rate'),ev.get('frames')
        captured=(timing.get('method') in ('local_tts','human_recording') and type(hz) is int and 8000<=hz<=192000
                  and type(frames) is int and 0<frames<=60*hz and duration==(frames*1000+hz-1)//hz
                  and isinstance(ev.get('audio_sha256'),str) and re.fullmatch('[0-9a-f]{64}',ev['audio_sha256']))
        if (not captured or not isinstance(line,str) or timing.get('narration_sha256')!=hashlib.sha256(line.encode()).hexdigest()
                or type(duration) is not int or duration<=0 or type(reserve) is not int or reserve<0
                or type(s.get('start_ms')) is not int or type(s.get('end_ms')) is not int
                or duration+reserve>s['end_ms']-s['start_ms']):
            check(f'script.shots[{i}].narration','实测记录与当前镜头时长或台词指纹不匹配','对本版台词重新试读并审核')
    shots=board.get('shots') or []
    original=script.get('shots') or []
    if not shots or len(shots)!=len(original):
        check('storyboard.shots','缺少与审定脚本对应的镜头','重新从当前脚本建立分镜')
    previous=0
    valid=[]
    for i,s in enumerate(shots):
        if not isinstance(s,dict):
            check(f'shots[{i}]','镜头结构不完整','按脚本重新建立分镜')
            continue
        if i>=len(original) or any(s.get(k)!=original[i].get(k) for k in TIMELINE_KEYS):
            check(f'shots[{i}].script_version','台词、字幕、核心点或时间与审定脚本不一致','在脚本中修订并试读，重新审核版本')
        start,end=s.get('start_ms'),s.get('end_ms')
        if type(start) is not int or type(end) is not int or start!=previous or end<=start:
            check(f'shots[{i}].start_ms','镜头时间不连续或非正时长','从 0 毫秒开始逐镜衔接')
            continue
        previous=end
        if type(s.get('independent_generation')) is not bool or any(not s.get(k) for k in ('action','visual','material_source','shot_id')):
            check(f'shots[{i}].visual','导演分镜缺少画面、主体动作、素材来源或独立生成方式','完善该镜头后重新审核分镜')
        valid.append(s)
    duration=script.get('duration_seconds')
    if type(duration) not in (int,float) or not 5<=duration<=30 or previous!=duration*1000:
        check('duration_seconds','影片目标必须为 5～30 秒且与镜头总时长精确一致','在编剧工作台修正时长并重新审核')
    return valid if len(valid)==len(shots) else []


def _bindings(c,studio_data,shots,bindings,check):
    files={r['asset_id']:r for r in studio_data['assets']}
    used={}
    bound=[[] for _ in shots]
    for i,b in enumerate(bindings):
        aid,ix,use=b['asset_id'],b['shot_index'],b['purpose']
        field=f'bindings[{i}]'
        if not 0<=ix<len(shots):
            check(field,'素材绑定的镜头不存在','选择当前分镜中的镜头')
            continue
        a=files.get(aid)
        if not a or use not in a['uses'] or a['type'] not in registry.PURPOSES[use]:
            check(field+'.asset_id','素材不存在、授权到期或用途未获授权','在本机登记实际文件、授权来源和相应用途，重新选择')
            continue
        if aid not in used and not asset_exists(c,aid):
            check(field+'.asset_id','已登记素材的实际文件缺失或指纹变化','重新入库并绑定经授权的原文件')
            continue
        if any(x['asset_id']==aid and x['purpose']==use for x in bound[ix]):
            check(field,'同一文件重复绑定同一镜头用途','移除重复绑定')
            continue
        entry=used.setdefault(aid,dict(a,shots=[],bindings=[],uses=[]))
        if ix not in entry['shots']:
            entry['shots'].append(ix)
        if use not in entry['uses']:
            entry['uses'].append(use)
        entry['bindings'].append(dict(shot_index=ix,purpose=use))
        bound[ix].append(dict(asset_id=aid,filename=a['filename'],type=a['type'],purpose=use))
    for i,s in enumerate(shots):
        if set(s.get('asset_ids') or [])-{a['asset_id'] for a in bound[i]}:
            check(f'shots[{i}].asset_ids','审定镜头指定的文件尚未绑定用途','为审核版的每个素材选择实际文件与用途')
        recordings=[a for a in bound[i] if a['purpose']=='screen_recording']
        if not s.get('independent_generation') and not recordings:
            check(f'shots[{i}].screen_recording','此镜头要求真实拍摄或录屏，尚未绑定原文件','登记并绑定获授权的实录视频')
        if recordings and max(files[a['asset_id']]['usable_duration_ms'] or 0 for a in recordings)<s['end_ms']-s['start_ms']:
            check(f'shots[{i}].screen_recording','实际解码的实录时长短于该镜头','绑定一份覆盖整个镜头时长的授权实录或修订镜头边界')
        if s.get('independent_generation') and recordings:
            check(f'shots[{i}].screen_recording','此分镜标为模型独立生成，绑定的实录画面与制作方式冲突','修改并审核分镜的制作方式或解除实录绑定')
        if not s.get('independent_generation') and any(a['purpose'] not in registry.POST_USES for a in bound[i]):
            check(f'shots[{i}].bindings','该镜头使用实录，模型参考素材无法提交','把参考素材绑定到生成镜头')
        for purpose in ('first_frame','last_frame'):
            if sum(a['purpose']==purpose for a in bound[i])>1:
                check(f'shots[{i}].{purpose}','单个镜头绑定了多张相同位置的帧','每个首帧、尾帧位置仅保留一个实际文件')
    return bound,list(used.values())


def _compatible(profile,refs,first,last):
    if last-first+1>profile['max_shots']:
        return False
    actual={}
    for ix in range(first,last+1):
        for ref in refs[ix]:
            purpose=ref['purpose']
            if purpose in registry.POST_USES:
                continue
            if (purpose=='first_frame' and ix!=first) or (purpose=='last_frame' and ix!=last):
                return False
            actual[(ref['asset_id'],purpose)]=(ref['type'],purpose)
    wanted=Counter(actual.values())
    observed=Counter((r['type'],r['purpose']) for r in profile['references'])
    # A receipt proves an actual combination, not every smaller or mixed combination.
    return wanted==observed


def _plan(shots,profiles,bound):
    """Minimum number of model calls; a recorded clip is always kept intact."""
    n=len(shots)
    paths={n:[]}
    for first in range(n-1,-1,-1):
        start=shots[first]['start_ms']
        if not shots[first].get('independent_generation'):
            if first+1 in paths:
                paths[first]=[dict(start_ms=start,end_ms=shots[first]['end_ms'],shot_indices=[first],
                                   production_method='postproduction',profile=None)]+paths[first+1]
            continue
        for last in range(n-1,first-1,-1):
            if last+1 not in paths or any(not s.get('independent_generation') for s in shots[first:last+1]):
                continue
            end=shots[last]['end_ms']
            profile=next((p for p in profiles if p['duration_ms']==end-start and _compatible(p,bound,first,last)),None)
            if not profile:
                continue
            new=[dict(start_ms=start,end_ms=end,shot_indices=list(range(first,last+1)),
                      production_method='seedance',profile=profile)]+paths[last+1]
            if first not in paths or len(new)<len(paths[first]):
                paths[first]=new
    return paths.get(0,[])


def _sec(ms):
    return f'{ms/1000:g}'


def _sound_plan(profiles,strategy,spoken):
    if strategy=='postproduction' or not profiles or not any(p['native_audio'] for p in profiles):
        return 'postproduction'
    if not all(p['native_audio'] for p in profiles) or strategy=='mixed':
        return 'mixed'
    if spoken and not all(p.get('chinese_speech') is True for p in profiles):
        return 'mixed'
    return 'native'


def build(c,script,board,options=None):
    o=_options(options)
    data=studio(c)
    checks=[]

    def check(field,message,fix):
        checks.append(dict(field=field,message=message,fix=fix))

    shots=_review(script,board,check)
    bound,files=_bindings(c,data,shots,o['bindings'],check)
    style=dict(DEFAULT_STYLE,**o['consistency'])
    continuity='。'.join(style.values())+'。'
    model=next((m for m in data['models'] if m['model_id']==o['model_id']),None)
    if not model:
        check('model_id','尚未选择已配置且通过实测的模型档位','由管理员登记有效的平台成功回执，再选择对应模型')
    profiles=[] if not model else [p for p in model['capabilities'] if p['ratio']==o['ratio']
              and (not o['resolution'] or p['resolution']==o['resolution']) and (not o['mode'] or p['mode']==o['mode'])]
    if model and not profiles:
        check('model_parameters','该档位缺少选定画幅、分辨率与模式的实测组合','选择能力表中的同一组参数或补充真实回执')
    segments=[]
    # Keep resolution consistent across the cut; never take a cross-product of independent observations.
    for resolution in sorted({p['resolution'] for p in profiles}):
        candidates=[p for p in profiles if p['resolution']==resolution]
        candidates.sort(key=lambda p:p['native_audio'] if o['audio_strategy']=='postproduction' else not p['native_audio'])
        plan=_plan(shots,candidates,bound)
        if plan and (not segments or len(plan)<len(segments)):
            segments=plan
    if profiles and shots and not segments:
        check('segments','无法在审定镜头边界内按已验证的时长、镜头数及素材组合生成','更换实测参数，或调整镜头边界／素材并重新审核')
    if shots and not any(s.get('independent_generation') for s in shots):
        check('shots.independent_generation','所有镜头均需实录，当前分镜没有模型生成镜头','按实录分镜后期制作；需要生成演绎镜头时先修订分镜')
    cap_by_shot={i:seg['profile'] for seg in segments if seg['profile'] for i in seg['shot_indices']}
    matched=[seg['profile'] for seg in segments if seg['profile']]
    audio=_sound_plan(matched,o['audio_strategy'],any(s.get('narration') for s in shots))
    has_post_audio=any(a['purpose'] in ('sound_effect','music') for group in bound for a in group)
    if audio=='native' and (has_post_audio or any(not s.get('independent_generation') for s in shots)):
        audio='mixed'
    goal=script.get('video_goal') or '讲清审定的核心知识点'
    core=script.get('core_point') or '待补齐'
    creative=script.get('creative_brief') or script.get('script_type') or '原创教学演示'
    global_prompt=(f'面向{script.get("target_audience") or "学习者"}，为{script.get("target_platform") or "目标平台"}制作'
        f'{script.get("duration_seconds","待定")}秒、{o["ratio"]}中文教育短片。创意：{creative}。视频目标：{goal}。'
        f'全片只讲「{core}」。采用清楚、自然的纪实教学质感。{continuity}'
        '将字幕、界面参数与准确操作画面交给后期。避免可读乱码、品牌水印、手指畸形、道具跳变与轴线反转。')
    if _unbound_reference(global_prompt,[]):
        check('consistency','创意或一致性描述含未解析的文件占位符','移除占位文字，在素材栏按真实文件名绑定')
    shot_prompts=[]
    subtitles=[]
    voiceover=[]
    sounds=[]
    cuts=[]
    frames=[]
    for i,s in enumerate(shots):
        start,end=s['start_ms'],s['end_ms']
        span=dict(start_ms=start,end_ms=end)
        for key in ('visual','action','material_source','narration','subtitle','sound','transition','role'):
            allowed=bound[i]
            if key=='sound':
                allowed=[a for a in allowed if a['purpose'] in ('sound_effect','music','voice')]
            if _unbound_reference(str(s.get(key) or ''),allowed):
                check(f'shots[{i}].{key}','该字段有未绑定的文件或用途不匹配的素材引用','绑定该镜头已授权的对应文件与用途，或修改分镜后重新审核')
        visual_refs=[a for a in bound[i] if a['purpose'] not in ('music','sound_effect')]
        refs='、'.join(a['filename']+'（'+PURPOSE_NAMES[a['purpose']]+'）' for a in visual_refs)
        for a in bound[i]:
            if a['purpose'] in ('first_frame','last_frame'):
                frames.append(dict(a,shot_index=i))
        frame='中近景固定机位，主体进入画面中心，神情专注' if i==0 else '从中景缓慢推至动作特写，演示者目光跟随操作'
        if i==len(shots)-1:
            frame+='；末帧保持稳定，表情放松'
        method='seedance' if s.get('independent_generation') else 'postproduction'
        profile=cap_by_shot.get(i,{})
        native_line=bool(audio=='native' and profile.get('chinese_speech') and s.get('narration'))
        if native_line:
            lip='人物正面自然口型同步。' if profile.get('lip_sync') is True else '使用画外旁白，镜头避开嘴部特写。'
            sound=f'中文台词／旁白：“{s["narration"]}”。{lip}'
        elif audio!='postproduction' and profile.get('native_audio'):
            sound='仅保留与动作同步的非语言环境声；台词后期配音，避免说话口型。'
        else:
            sound='台词与声音后期配制；避免说话口型。'
        if method=='postproduction':
            prompt=(f'后期实录镜头。内容：{s.get("visual","")}。剪辑动作：{s.get("action","")}。按记录的真实操作剪辑，'
                    f'保留真实参数和界面，素材：{refs or "待绑定实际实录文件"}。')
        else:
            prompt=(f'{s.get("role") or "演示"}镜头，时长{_sec(end-start)}秒。核心：{core}。'
                    f'画面构图：{s.get("visual","")}。主体动作：{s.get("action","")}。{frame}。'
                    f'{continuity}{"实际参考文件："+refs+"。" if refs else ""}{sound}'
                    '本镜只生成原创人物、道具和场景底片。画面涉及的文字、知识卡、软件界面留空由后期叠加。')
        shot_prompts.append(dict(**span,shot_index=i,shot_id=s.get('shot_id'),prompt=prompt,production_method=method,
                asset_ids=list(dict.fromkeys(a['asset_id'] for a in bound[i])),
                independently_renderable=bool(method=='seedance' and any(
                p['duration_ms']==end-start and p['resolution']==profile.get('resolution') and p['mode']==profile.get('mode')
                and _compatible(p,bound,i,i) for p in profiles))))
        subtitles.append(dict(**span,text=s.get('subtitle') or ''))
        voiceover.append(dict(**span,text=s.get('narration') or '',delivery='native' if native_line else 'postproduction'))
        audio_files=[a for a in bound[i] if a['purpose'] in ('music','sound_effect')]
        sounds.append(dict(**span,text=s.get('sound') or '自然环境底噪',
                delivery='native' if not audio_files and profile.get('native_audio') and audio!='postproduction' else 'postproduction',
                assets=audio_files))
        cuts.append(dict(at_ms=end,text=s.get('transition') or '在动作收束处切换'))
    editing='按审定时间轴逐段拼接，在切点匹配人物位置、光线、视线与运动方向。实录操作、参数和中文字幕在后期叠加。成片按实测帧长对齐音乐及配音。'
    if audio=='postproduction':
        editing+='生成片段即使含原声音轨也先静音，使用已试读旁白、后配环境声和自制或授权配乐。'
    else:
        editing+='校对原生声与实测口播时长，需外配的镜头在剪辑台对齐。配乐采用自制或授权音轨。'
    for seg in segments:
        profile=seg.pop('profile')
        seg['duration_ms']=seg['end_ms']-seg['start_ms']
        seg['model_parameters']=(dict(model_id=model['model_id'],mode=profile['mode'],ratio=profile['ratio'],
              resolution=profile['resolution'],duration_ms=profile['duration_ms'],generate_audio=profile['native_audio'],
              capability_receipt=profile['evidence_id']) if profile else None)
        seg['prompt']='\n'.join(f'片内 {_sec(shots[i]["start_ms"]-seg["start_ms"])}～{_sec(shots[i]["end_ms"]-seg["start_ms"])} 秒：'
                               +shot_prompts[i]['prompt'] for i in seg['shot_indices'])
    post=dict(editing=editing,subtitles=subtitles,voiceover=voiceover,sound=sounds,transitions=cuts,audio_strategy=audio)
    text=[global_prompt]
    for i,shot in enumerate(shot_prompts):
        text.append(f'第{i+1}镜（{_sec(shot["start_ms"])}～{_sec(shot["end_ms"])}秒） {shot["prompt"]}')
    text.append(editing)
    for i,s in enumerate(subtitles):
        text.append(f'第{i+1}镜字幕：{s["text"] or "无"}；配音：{voiceover[i]["text"] or "无"}；音效：{sounds[i]["text"]}；转场：{cuts[i]["text"]}。')
    for n,seg in enumerate(segments,1):
        par=seg['model_parameters']
        desc=(f"{par['model_id']}，{par['mode']}，{par['ratio']}，{par['resolution']}，原生声音{'开' if par['generate_audio'] else '关'}" if par else '实录剪辑')
        text.append(f"第{n}段（{_sec(seg['start_ms'])}～{_sec(seg['end_ms'])}秒）：{desc}，镜头 "+'、'.join(str(i+1) for i in seg['shot_indices']))
    for file in files:
        use='、'.join(f"第{b['shot_index']+1}镜{PURPOSE_NAMES[b['purpose']]}" for b in file['bindings'])
        text.append(f"素材 {file['filename']}（{file['type']}，{file['asset_id']}）用于{use}。")
    return dict(schema_version=VERSION,options=o,global_prompt=global_prompt,full_prompt='\n\n'.join(text),
                shot_prompts=shot_prompts,postproduction=post,model_parameters=dict(model_id=o['model_id'],
                ratio=o['ratio'],resolution=matched[0]['resolution'] if matched else o['resolution'],audio_strategy=audio),
                segments=segments,assets=files,frame_references=frames,consistency=style,checks=checks,ready=not checks,
                script_id=script.get('id'),script_version=script.get('version'),storyboard_id=board.get('id'),
                storyboard_version=board.get('version'),source_ids=list(script.get('source_ids') or []))


def export(c,script,board,options=None):
    package=build(c,script,board,options)
    if not package['ready']:
        raise ValueError('提示词尚未通过制作校验。'+'；'.join(x['field']+'：'+x['message']+'。'+x['fix'] for x in package['checks']))
    return package
